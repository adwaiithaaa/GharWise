"""AWS API Gateway + Lambda handler enforcing Cognito JWT auth, household isolation & RBAC."""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .config import load_config
from .coordinator import (
    build_household_availability_overview,
    coordinate_natural_language,
    detect_conflicts,
    validate_grocery_payload,
    validate_schedule_payload,
)
from .integrations import (
    BillIntegrationError,
    build_monthly_bills_breakdown,
    create_bill_presigned_download,
    create_bill_presigned_upload,
    delete_s3_bill_object,
    dispatch_notification,
    extract_bill_from_s3_ocr,
    extract_bill_metadata,
    parse_whatsapp_forward,
    save_or_dedupe_bill,
)
from .permissions import (
    PermissionError,
    filter_event_for_viewer,
    filter_schedule_for_viewer,
    require_household_member,
    require_permission,
)
from .repository import DuplicateMembershipError, HouseholdRepository

logger = logging.getLogger("gharwise.lambda")

_CONFIG = load_config()
_REPO = HouseholdRepository(_CONFIG)

_ALLOWED_JOIN_ROLES = {"Parent", "Member", "Child"}


def _resolve_cors_origin(event: Dict[str, Any]) -> str:
    allowed = _CONFIG.allowed_origins_list
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    req_origin = (headers.get("origin") or "").strip().rstrip("/")
    if req_origin and req_origin in allowed:
        return req_origin
    return allowed[0]


def _response(
    status: int,
    body: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    origin = _resolve_cors_origin(event or {})
    allowed_headers = (
        "Content-Type,Authorization,X-Household-Id"
        if _CONFIG.is_aws_enabled
        else "Content-Type,Authorization,X-Demo-User-Id,X-Household-Id"
    )
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",
            "Access-Control-Allow-Headers": allowed_headers,
            "Access-Control-Allow-Methods": "GET,POST,PATCH,DELETE,OPTIONS",
            "Vary": "Origin",
        },
        "body": json.dumps(body),
    }


def _extract_jwt_claims(event: Dict[str, Any]) -> Dict[str, Any]:
    authorizer = event.get("requestContext", {}).get("authorizer", {})
    jwt_claims = authorizer.get("jwt", {}).get("claims")
    if isinstance(jwt_claims, dict) and jwt_claims:
        return jwt_claims
    rest_claims = authorizer.get("claims")
    if isinstance(rest_claims, dict) and rest_claims:
        return rest_claims
    return {}


def _extract_auth_context(event: Dict[str, Any]) -> Dict[str, Optional[str]]:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    query = event.get("queryStringParameters") or {}
    claims = _extract_jwt_claims(event)

    cognito_sub = (claims.get("sub") or "").strip() or None
    claim_email = (claims.get("email") or "").strip()
    claim_name = (
        (claims.get("name") or claims.get("given_name") or "").strip()
        or (claim_email.split("@")[0] if claim_email else "")
    )
    requested_household_id = (
        headers.get("x-household-id") or query.get("householdId") or ""
    ).strip() or None

    if _CONFIG.is_aws_enabled:
        if not cognito_sub:
            raise PermissionError(
                "Authentication required: missing verified Cognito JWT subject.",
                status_code=401,
            )
        return {
            "userId": cognito_sub,
            "email": claim_email,
            "name": claim_name,
            "requestedHouseholdId": requested_household_id,
        }

    # Local demo mode fallback when AWS mode is disabled
    demo_user_id = cognito_sub or headers.get("x-demo-user-id", "mem-adwaitha")
    demo_household_id = requested_household_id or "hh-sharma"
    return {
        "userId": demo_user_id,
        "email": claim_email,
        "name": claim_name,
        "requestedHouseholdId": demo_household_id,
    }


def _resolve_household_id(user_id: str, requested_household_id: Optional[str]) -> str:
    if not _CONFIG.is_aws_enabled:
        return requested_household_id or "hh-sharma"

    memberships = _REPO.get_user_memberships(user_id)
    member_household_ids = {m.get("householdId") for m in memberships if m.get("householdId")}

    if requested_household_id:
        if requested_household_id not in member_household_ids:
            raise PermissionError(
                "Access denied: user does not belong to this household.",
                status_code=403,
            )
        return requested_household_id

    if len(memberships) == 0:
        raise PermissionError(
            "No household membership found for this user. Create or join a household first.",
            status_code=403,
        )
    if len(memberships) == 1:
        return memberships[0]["householdId"]

    raise PermissionError(
        "Multiple household memberships found. Specify X-Household-Id.",
        status_code=400,
    )


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()
    path = event.get("rawPath") or event.get("path") or "/api/health"

    if method == "OPTIONS":
        return _response(200, {"ok": True}, event)

    try:
        body = json.loads(event.get("body") or "{}") if event.get("body") else {}
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid JSON request body."}, event)

    if path == "/api/health":
        return _response(
            200,
            {
                "status": "ok",
                "service": "GharWise API",
                "mode": "aws" if _CONFIG.is_aws_enabled else "demo",
                "awsServices": {
                    "dynamodb": bool(_CONFIG.dynamodb_table),
                    "s3": bool(_CONFIG.s3_bucket),
                    "textract": False,
                    "billOcr": _CONFIG.is_s3_bills_configured,
                    "bedrock": _CONFIG.is_bedrock_configured,
                    "cognito": bool(_CONFIG.cognito_user_pool_id),
                    "sns": bool(_CONFIG.sns_topic_arn),
                },
            },
            event,
        )

    try:
        auth = _extract_auth_context(event)
        user_id = auth["userId"] or ""
        requested_household_id = auth["requestedHouseholdId"]

        if method == "GET" and path == "/api/memberships":
            memberships = _REPO.get_user_memberships(user_id)
            return _response(200, {"memberships": memberships}, event)

        # Create household route (uses verified Cognito subject & claims in AWS mode)
        if method == "POST" and path == "/api/households":
            hh_name = (body.get("name") or "").strip() or "My Household"
            hh_id = f"hh-{uuid.uuid4().hex[:8]}"
            prefix = "".join(ch for ch in hh_name.upper() if ch.isalnum())[:6] or "HOME"
            invite_code = f"{prefix}-{uuid.uuid4().hex[:4].upper()}"
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

            founder_name = (
                (auth["name"] or (body.get("founderName") or "").strip() or "Admin")
                if _CONFIG.is_aws_enabled
                else ((body.get("founderName") or "").strip() or auth["name"] or "Admin")
            )
            founder_email = (
                (auth["email"] or "")
                if _CONFIG.is_aws_enabled
                else (body.get("founderEmail") or auth["email"] or "admin@gharwise.demo")
            )

            household = {
                "id": hh_id,
                "name": hh_name,
                "inviteCode": invite_code,
                "createdAt": now_iso,
                "timezone": "Asia/Kolkata",
                "currency": "INR",
            }
            founder = {
                "id": f"mem-{uuid.uuid4().hex[:8]}",
                "householdId": hh_id,
                "cognitoSub": user_id,
                "name": founder_name,
                "displayName": founder_name,
                "email": founder_email,
                "role": "Admin",
                "color": "#236B45",
                "avatarBg": "#E6F2EA",
                "scheduleVisibility": "full",
                "statusNote": "Available",
            }
            created = _REPO.create_household(household, founder)
            return _response(201, created, event)

        # Join household via invitation code
        if method == "POST" and path == "/api/households/join":
            invite_code = (body.get("inviteCode") or "").strip()
            if not invite_code:
                return _response(400, {"error": "Invitation code is required."}, event)

            hh = _REPO.find_household_by_invite(invite_code)
            if not hh:
                return _response(404, {"error": "Invalid household invitation code."}, event)

            requested_role = body.get("role", "Member")
            safe_role = requested_role if requested_role in _ALLOWED_JOIN_ROLES else "Member"
            member_name = (
                (auth["name"] or (body.get("name") or "").strip() or "Family Member")
                if _CONFIG.is_aws_enabled
                else ((body.get("name") or "").strip() or auth["name"] or "New Member")
            )
            member_email = (
                (auth["email"] or "")
                if _CONFIG.is_aws_enabled
                else (body.get("email") or auth["email"] or "")
            )

            member = {
                "id": f"mem-{uuid.uuid4().hex[:8]}",
                "householdId": hh["id"],
                "cognitoSub": user_id,
                "name": member_name,
                "displayName": member_name,
                "email": member_email,
                "role": safe_role,
                "color": "#4A8BB8",
                "avatarBg": "#E4F0F9",
                "scheduleVisibility": "full",
                "statusNote": "Joined household",
            }
            try:
                _REPO.join_household_member(hh["id"], member)
            except DuplicateMembershipError as dup_err:
                return _response(409, {"error": str(dup_err)}, event)

            return _response(201, {"household": hh, "member": member}, event)

        # All remaining routes require verified membership in the target household
        household_id = _resolve_household_id(user_id, requested_household_id)
        bundle = _REPO.get_household_bundle(household_id)
        if not bundle.get("household"):
            return _response(404, {"error": "Household not found."}, event)

        viewer = require_household_member(
            bundle["members"],
            user_id,
            household_id,
            aws_mode=_CONFIG.is_aws_enabled,
        )
        members_by_id = {m["id"]: m for m in bundle["members"]}

        if method == "GET" and path == "/api/workspace":
            visible_events = []
            for ev in bundle["events"]:
                filtered = filter_event_for_viewer(ev, viewer, members_by_id)
                if filtered:
                    visible_events.append(filtered)
            visible_schedules = []
            for sched in bundle.get("personalSchedules", []):
                filtered_sched = filter_schedule_for_viewer(sched, viewer, members_by_id)
                if filtered_sched:
                    visible_schedules.append(filtered_sched)
            bundle["events"] = visible_events
            bundle["personalSchedules"] = visible_schedules
            bundle["currentMember"] = viewer
            bundle["mode"] = "aws" if _CONFIG.is_aws_enabled else "demo"
            return _response(200, bundle, event)

        if method == "GET" and path == "/api/schedules":
            query_params = event.get("queryStringParameters") or {}
            filter_member_id = (query_params.get("memberId") or "").strip()
            visible_schedules = []
            for sched in bundle.get("personalSchedules", []):
                if filter_member_id and sched.get("memberId") != filter_member_id:
                    continue
                filtered_sched = filter_schedule_for_viewer(sched, viewer, members_by_id)
                if filtered_sched:
                    visible_schedules.append(filtered_sched)
            return _response(200, {"schedules": visible_schedules}, event)

        if method == "GET" and path == "/api/availability":
            query_params = event.get("queryStringParameters") or {}
            q_date = (query_params.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
            q_start = (query_params.get("startTime") or "09:00").strip()
            q_end = (query_params.get("endTime") or "10:00").strip()
            try:
                datetime.strptime(q_date, "%Y-%m-%d")
            except ValueError:
                return _response(400, {"error": "Invalid date parameter. Expected YYYY-MM-DD."}, event)
            import re as _re

            if not _re.match(r"^\d{2}:\d{2}$", q_start) or not _re.match(r"^\d{2}:\d{2}$", q_end) or q_start == q_end:
                return _response(
                    400,
                    {"error": "startTime and endTime must be distinct HH:MM times."},
                    event,
                )

            visible_events = [
                fe
                for fe in (filter_event_for_viewer(ev, viewer, members_by_id) for ev in bundle["events"])
                if fe is not None
            ]
            visible_schedules = [
                fs
                for fs in (
                    filter_schedule_for_viewer(sc, viewer, members_by_id)
                    for sc in bundle.get("personalSchedules", [])
                )
                if fs is not None
            ]
            overview = build_household_availability_overview(
                bundle["members"],
                visible_events,
                visible_schedules,
                q_date,
                q_start,
                q_end,
                travel_buffer_mins=0,
            )
            return _response(200, overview, event)

        if method == "POST" and path == "/api/schedules":
            require_permission(viewer, "manage_own_schedule")
            if body.get("memberId") and body.get("memberId") != viewer["id"]:
                return _response(
                    403,
                    {"error": "Access denied: you can only create personal schedule entries for yourself."},
                    event,
                )
            normalized, validation_err = validate_schedule_payload(body)
            if validation_err or not normalized:
                return _response(400, {"error": validation_err or "Invalid schedule data."}, event)
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            entry = {
                "id": f"sched-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "memberId": viewer["id"],
                "createdAt": now_iso,
                "updatedAt": now_iso,
                **normalized,
            }
            if viewer.get("cognitoSub"):
                entry["cognitoSub"] = viewer["cognitoSub"]
            conflicts = detect_conflicts(
                bundle["events"],
                viewer["id"],
                entry["date"],
                entry["startTime"],
                entry["endTime"],
                travel_buffer_mins=0,
                personal_schedules=bundle.get("personalSchedules", []),
            )
            _REPO.put_entity("personalSchedules", entry, "SCHEDULE")
            return _response(201, {"schedule": entry, "conflicts": conflicts}, event)

        if path.startswith("/api/schedules/") and method in ("PATCH", "PUT", "DELETE"):
            schedule_id = path.split("/api/schedules/", 1)[1].strip("/")
            if not schedule_id or "/" in schedule_id:
                return _response(404, {"error": "Schedule entry not found."}, event)
            existing = next(
                (s for s in bundle.get("personalSchedules", []) if s.get("id") == schedule_id),
                None,
            )
            if not existing:
                return _response(404, {"error": "Personal schedule entry not found."}, event)
            if existing.get("memberId") != viewer["id"]:
                return _response(
                    403,
                    {"error": "Access denied: you can only manage your own personal schedule entries."},
                    event,
                )
            require_permission(viewer, "manage_own_schedule")

            if method == "DELETE":
                _REPO.delete_entity("personalSchedules", household_id, schedule_id, "SCHEDULE")
                return _response(200, {"deleted": True, "id": schedule_id}, event)

            if body.get("memberId") and body.get("memberId") != viewer["id"]:
                return _response(
                    403,
                    {"error": "Access denied: cannot reassign personal schedule ownership."},
                    event,
                )
            normalized, validation_err = validate_schedule_payload(body, existing=existing)
            if validation_err or not normalized:
                return _response(400, {"error": validation_err or "Invalid schedule data."}, event)
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            updated_entry = {
                "id": existing["id"],
                "householdId": household_id,
                "memberId": viewer["id"],
                "createdAt": existing.get("createdAt", now_iso),
                "updatedAt": now_iso,
                **normalized,
            }
            if existing.get("cognitoSub"):
                updated_entry["cognitoSub"] = existing["cognitoSub"]
            elif viewer.get("cognitoSub"):
                updated_entry["cognitoSub"] = viewer["cognitoSub"]
            conflicts = detect_conflicts(
                bundle["events"],
                viewer["id"],
                updated_entry["date"],
                updated_entry["startTime"],
                updated_entry["endTime"],
                travel_buffer_mins=0,
                personal_schedules=bundle.get("personalSchedules", []),
                exclude_schedule_id=schedule_id,
            )
            _REPO.put_entity("personalSchedules", updated_entry, "SCHEDULE")
            return _response(200, {"schedule": updated_entry, "conflicts": conflicts}, event)

        if method == "POST" and path == "/api/ai/coordinate":
            require_permission(viewer, "use_ai_coordinator")
            instruction = (body.get("instruction") or "").strip()
            if not instruction:
                return _response(400, {"error": "Instruction text is required."}, event)
            ref_date = body.get("referenceDate") or datetime.now().strftime("%Y-%m-%d")
            result = coordinate_natural_language(instruction, bundle, ref_date, _CONFIG)
            return _response(200, result, event)

        if method == "POST" and path == "/api/suggestions/confirm":
            require_permission(viewer, "confirm_ai_suggestion")
            sug_id = body.get("suggestionId")
            decision = body.get("decision", "accept")
            override_member_id = body.get("assignedToId")
            sug = next((s for s in bundle["suggestions"] if s["id"] == sug_id), None)
            if not sug:
                return _response(404, {"error": "Suggestion not found."}, event)
            sug["status"] = "accepted" if decision in ("accept", "modify") else "rejected"
            assignee_id = override_member_id or sug["recommendedMemberId"]
            _REPO.put_entity("suggestions", sug, "SUGGESTION")

            created_task = None
            if decision in ("accept", "modify"):
                assignee = members_by_id.get(assignee_id, viewer)
                created_task = {
                    "id": f"tsk-{uuid.uuid4().hex[:8]}",
                    "householdId": household_id,
                    "title": sug["title"],
                    "assignedToId": assignee["id"],
                    "createdById": viewer["id"],
                    "dueDate": sug["date"],
                    "priority": "High",
                    "category": "Coordination",
                    "status": "Pending",
                    "accepted": True,
                }
                _REPO.put_entity("tasks", created_task, "TASK")
                notif = {
                    "id": f"not-{uuid.uuid4().hex[:8]}",
                    "householdId": household_id,
                    "title": "Assignment Confirmed",
                    "message": f"{assignee['name']} was assigned: {sug['title']}",
                    "type": "coordination",
                    "read": False,
                    "channel": "SNS + EventBridge",
                    "createdAt": "Just now",
                }
                _REPO.put_entity("notifications", notif, "NOTIFICATION")
                dispatch_notification(household_id, notif["title"], notif["message"], "SNS", _CONFIG)

            return _response(200, {"suggestion": sug, "createdTask": created_task}, event)

        if method == "POST" and path == "/api/events":
            require_permission(viewer, "create_event")
            for required_key in ("title", "date", "startTime", "endTime"):
                if not body.get(required_key):
                    return _response(400, {"error": f"Missing required field: {required_key}."}, event)
            conflicts = detect_conflicts(
                bundle["events"],
                body.get("memberId", viewer["id"]),
                body["date"],
                body["startTime"],
                body["endTime"],
                personal_schedules=bundle.get("personalSchedules", []),
            )
            new_event = {
                "id": f"evt-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "title": body["title"],
                "memberId": body.get("memberId", viewer["id"]),
                "assignedToId": body.get("assignedToId"),
                "date": body["date"],
                "startTime": body["startTime"],
                "endTime": body["endTime"],
                "category": body.get("category", "Family"),
                "location": body.get("location", ""),
                "recurrence": body.get("recurrence", "none"),
                "reminderMinutes": body.get("reminderMinutes", 30),
                "visibility": body.get("visibility", "full"),
                "status": "Confirmed",
            }
            _REPO.put_entity("events", new_event, "EVENT")
            return _response(201, {"event": new_event, "conflicts": conflicts}, event)

        if method == "POST" and path == "/api/tasks":
            require_permission(viewer, "create_task")
            if not body.get("title"):
                return _response(400, {"error": "Missing required field: title."}, event)
            task = {
                "id": f"tsk-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "title": body["title"],
                "assignedToId": body.get("assignedToId", viewer["id"]),
                "createdById": viewer["id"],
                "dueDate": body.get("dueDate", datetime.now().strftime("%Y-%m-%d")),
                "priority": body.get("priority", "Medium"),
                "category": body.get("category", "Household"),
                "status": body.get("status", "Pending"),
                "accepted": body.get("assignedToId", viewer["id"]) == viewer["id"],
            }
            _REPO.put_entity("tasks", task, "TASK")
            return _response(201, {"task": task}, event)

        if method == "GET" and path == "/api/groceries":
            require_permission(viewer, "manage_groceries")
            query_params = event.get("queryStringParameters") or {}
            q_cat = (query_params.get("category") or "").strip()
            q_purchased = (query_params.get("purchased") or "").strip().lower()
            q_assigned = (query_params.get("assignedToId") or "").strip()
            items = list(bundle.get("groceries", []))
            if q_cat and q_cat.lower() != "all":
                items = [g for g in items if g.get("category") == q_cat]
            if q_purchased in ("true", "false"):
                want = q_purchased == "true"
                items = [g for g in items if bool(g.get("purchased", False)) is want]
            if q_assigned and q_assigned.lower() != "all":
                if q_assigned.lower() == "unassigned":
                    items = [g for g in items if not g.get("assignedToId")]
                else:
                    items = [g for g in items if g.get("assignedToId") == q_assigned]
            return _response(200, {"groceries": items}, event)

        if method == "POST" and path == "/api/groceries":
            require_permission(viewer, "manage_groceries")
            normalized, err = validate_grocery_payload(body, bundle["members"])
            if err or not normalized:
                return _response(400, {"error": err or "Invalid grocery item data."}, event)

            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            allow_merge = bool(body.get("mergeDuplicates", True))
            existing_match = (
                next(
                    (
                        g
                        for g in bundle.get("groceries", [])
                        if (g.get("name") or "").strip().lower() == normalized["name"].lower()
                    ),
                    None,
                )
                if allow_merge
                else None
            )

            if existing_match:
                merged_item = {
                    **existing_match,
                    "quantity": normalized["quantity"] or existing_match.get("quantity", "1"),
                    "unit": normalized["unit"] if body.get("unit") is not None else existing_match.get("unit", ""),
                    "category": normalized["category"] if body.get("category") else existing_match.get("category", "Pantry"),
                    "priority": normalized["priority"] if body.get("priority") else existing_match.get("priority", "Medium"),
                    "assignedToId": normalized["assignedToId"] if "assignedToId" in body else existing_match.get("assignedToId"),
                    "notes": normalized["notes"] or existing_match.get("notes", ""),
                    "recurring": normalized["recurring"] if "recurring" in body else bool(existing_match.get("recurring", False)),
                    "purchased": False,
                    "updatedAt": now_iso,
                }
                _REPO.put_entity("groceries", merged_item, "GROCERY")
                return _response(200, {"grocery": merged_item, "duplicateMerged": True}, event)

            new_grocery = {
                "id": f"grc-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                **normalized,
                "addedById": viewer["id"],
                "createdById": viewer["id"],
                "createdAt": now_iso,
                "updatedAt": now_iso,
            }
            _REPO.put_entity("groceries", new_grocery, "GROCERY")
            return _response(201, {"grocery": new_grocery, "duplicateMerged": False}, event)

        if path.startswith("/api/groceries/") and method in ("PATCH", "PUT", "DELETE"):
            require_permission(viewer, "manage_groceries")
            grocery_id = path.split("/api/groceries/", 1)[1].strip("/")
            if not grocery_id or "/" in grocery_id:
                return _response(404, {"error": "Grocery item not found."}, event)

            existing = next(
                (g for g in bundle.get("groceries", []) if g.get("id") == grocery_id),
                None,
            )
            if not existing:
                return _response(404, {"error": "Grocery item not found in household."}, event)

            if method == "DELETE":
                _REPO.delete_entity("groceries", household_id, grocery_id, "GROCERY")
                return _response(200, {"deleted": True, "id": grocery_id}, event)

            normalized, err = validate_grocery_payload(body, bundle["members"], existing=existing)
            if err or not normalized:
                return _response(400, {"error": err or "Invalid grocery update data."}, event)

            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            updated_grocery = {
                "id": existing["id"],
                "householdId": household_id,
                **normalized,
                "addedById": existing.get("addedById") or existing.get("createdById") or viewer["id"],
                "createdById": existing.get("createdById") or existing.get("addedById") or viewer["id"],
                "createdAt": existing.get("createdAt", now_iso),
                "updatedAt": now_iso,
            }
            _REPO.put_entity("groceries", updated_grocery, "GROCERY")
            return _response(200, {"grocery": updated_grocery}, event)

        if method == "GET" and path == "/api/bills":
            require_permission(viewer, "manage_bills")
            household_bills = sorted(
                list(bundle.get("bills", [])),
                key=lambda b: (b.get("uploadedAt") or b.get("createdAt") or b.get("dueDate") or ""),
                reverse=True,
            )
            return _response(
                200,
                {
                    "bills": household_bills,
                    "breakdown": build_monthly_bills_breakdown(household_bills),
                },
                event,
            )

        if method == "POST" and path == "/api/bills/upload-url":
            require_permission(viewer, "manage_bills")
            filename = (body.get("filename") or "").strip()
            if not filename:
                return _response(400, {"error": "Document filename is required."}, event)
            raw_size = body.get("fileSize")
            file_size = int(raw_size) if raw_size is not None else None
            upload_info = create_bill_presigned_upload(
                household_id,
                filename=filename,
                content_type=body.get("contentType"),
                config=_CONFIG,
                file_size=file_size,
            )
            return _response(200, upload_info, event)

        if method == "POST" and path == "/api/bills/process":
            require_permission(viewer, "manage_bills")
            s3_key = (body.get("s3Key") or "").strip()
            filename = (body.get("filename") or "").strip() or (s3_key.rsplit("/", 1)[-1] if s3_key else "")
            if not s3_key or not filename:
                return _response(400, {"error": "s3Key and filename are required."}, event)

            extracted = extract_bill_from_s3_ocr(
                household_id=household_id,
                s3_key=s3_key,
                filename=filename,
                config=_CONFIG,
                content_type=body.get("contentType"),
            )

            now_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            title = (body.get("title") or "").strip() or (
                f"{extracted['provider']} {extracted['billType']} Bill"
                if extracted.get("provider")
                else f"{extracted['billType']} Bill"
            )
            bill_id = (body.get("billId") or "").strip() or f"bil-{uuid.uuid4().hex[:8]}"
            recurring = bool(body.get("recurring", False))
            candidate = {
                "id": bill_id,
                "householdId": household_id,
                "title": title,
                "provider": extracted.get("provider", ""),
                "currency": extracted.get("currency") or "",
                "category": extracted["billType"],
                "amount": extracted["amount"],
                "dueDate": extracted["dueDate"],
                "billingDate": extracted.get("billingDate", ""),
                "status": "Upcoming",
                "recurring": recurring,
                "s3Key": extracted["s3Key"],
                "contentType": extracted.get("contentType", ""),
                "fileSize": extracted.get("s3ObjectSize"),
                "extractionMethod": extracted["extractionMethod"],
                "uploadedAt": now_date,
                "createdById": viewer["id"],
            }
            saved_bill, deduped = save_or_dedupe_bill(
                _REPO, household_id, bundle.get("bills", []), candidate
            )
            updated_bills = [b for b in bundle.get("bills", []) if b.get("id") != saved_bill["id"]]
            updated_bills.insert(0, saved_bill)
            return _response(
                200 if deduped else 201,
                {
                    "bill": saved_bill,
                    "duplicateMerged": deduped,
                    "breakdown": build_monthly_bills_breakdown(updated_bills),
                },
                event,
            )

        if path.startswith("/api/bills/") and path.endswith("/download-url") and method == "GET":
            require_permission(viewer, "manage_bills")
            bill_id = path[len("/api/bills/") : -len("/download-url")].strip("/")
            existing = next((b for b in bundle.get("bills", []) if b.get("id") == bill_id), None)
            if not existing:
                return _response(404, {"error": "Bill document not found in household."}, event)
            dl = create_bill_presigned_download(household_id, existing.get("s3Key", ""), _CONFIG)
            return _response(200, dl, event)

        if path.startswith("/api/bills/") and method in ("PATCH", "PUT", "DELETE"):
            require_permission(viewer, "manage_bills")
            bill_id = path.split("/api/bills/", 1)[1].strip("/")
            if not bill_id or "/" in bill_id:
                return _response(404, {"error": "Bill document not found."}, event)
            existing = next((b for b in bundle.get("bills", []) if b.get("id") == bill_id), None)
            if not existing:
                return _response(404, {"error": "Bill document not found in household."}, event)

            if method == "DELETE":
                if existing.get("s3Key"):
                    delete_s3_bill_object(household_id, existing["s3Key"], _CONFIG)
                _REPO.delete_entity("bills", household_id, bill_id, "BILL")
                remaining = [b for b in bundle.get("bills", []) if b.get("id") != bill_id]
                return _response(
                    200,
                    {
                        "deleted": True,
                        "id": bill_id,
                        "breakdown": build_monthly_bills_breakdown(remaining),
                    },
                    event,
                )

            updated_bill = dict(existing)
            if "status" in body and body["status"] in ("Upcoming", "Paid", "Overdue"):
                updated_bill["status"] = body["status"]
            if "title" in body and str(body["title"]).strip():
                updated_bill["title"] = str(body["title"]).strip()[:140]
            if "recurring" in body:
                updated_bill["recurring"] = bool(body["recurring"])
            if "dueDate" in body and str(body["dueDate"]).strip():
                updated_bill["dueDate"] = str(body["dueDate"]).strip()
            if "amount" in body and body["amount"] is not None:
                updated_bill["amount"] = round(float(body["amount"]), 2)
            updated_bill["updatedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            _REPO.put_entity("bills", updated_bill, "BILL")
            updated_bills = [
                updated_bill if b.get("id") == bill_id else b for b in bundle.get("bills", [])
            ]
            return _response(
                200,
                {
                    "bill": updated_bill,
                    "breakdown": build_monthly_bills_breakdown(updated_bills),
                },
                event,
            )

        if method == "POST" and path == "/api/bills/extract":
            require_permission(viewer, "manage_bills")
            extracted = extract_bill_metadata(
                body.get("filename", "bill.pdf"), body.get("rawText", ""), _CONFIG
            )
            return _response(200, extracted, event)

        if method == "POST" and path == "/api/webhooks/whatsapp":
            parsed = parse_whatsapp_forward(body.get("message", ""))
            rev = {
                "id": f"rev-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "source": "WhatsApp Forward",
                "sender": body.get("sender", viewer["name"]),
                "subject": body.get("message", ""),
                "extractedType": parsed["extractedType"],
                "extractedTitle": body.get("message", "")[:60],
                "extractedDate": datetime.now().strftime("%Y-%m-%d"),
                "extractedTime": parsed["extractedTime"],
                "status": "pending",
            }
            _REPO.put_entity("reviewQueue", rev, "REVIEW")
            return _response(201, {"reviewItem": rev, "requiresConfirmation": True}, event)

        return _response(404, {"error": f"Route {method} {path} not found."}, event)

    except PermissionError as err:
        return _response(err.status_code, {"error": str(err)}, event)
    except BillIntegrationError as err:
        return _response(err.status_code, {"error": str(err)}, event)
    except Exception:
        logger.exception("Unhandled error processing %s %s", method, path)
        return _response(500, {"error": "Internal server error."}, event)
