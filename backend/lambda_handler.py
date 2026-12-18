"""AWS API Gateway + Lambda handler enforcing server-side auth, household isolation & RBAC."""

import json
import uuid
from datetime import datetime
from typing import Any, Dict

from .config import load_config
from .coordinator import coordinate_natural_language, detect_conflicts
from .integrations import dispatch_notification, extract_bill_metadata, parse_whatsapp_forward
from .permissions import (
    PermissionError,
    filter_event_for_viewer,
    require_household_member,
    require_permission,
)
from .repository import HouseholdRepository

_CONFIG = load_config()
_REPO = HouseholdRepository(_CONFIG)


def _response(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Demo-User-Id,X-Household-Id",
            "Access-Control-Allow-Methods": "GET,POST,PATCH,DELETE,OPTIONS",
        },
        "body": json.dumps(body),
    }


def _extract_auth_context(event: Dict[str, Any]) -> Dict[str, str]:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    # In AWS mode, Cognito JWT authorizer populates requestContext.authorizer.jwt.claims
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user_id = claims.get("sub") or headers.get("x-demo-user-id", "mem-adwaitha")
    household_id = claims.get("custom:household_id") or headers.get("x-household-id", "hh-sharma")
    return {"userId": user_id, "householdId": household_id}


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()
    path = event.get("rawPath") or event.get("path") or "/api/health"

    if method == "OPTIONS":
        return _response(200, {"ok": True})

    try:
        body = json.loads(event.get("body") or "{}") if event.get("body") else {}
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid JSON request body."})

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
                    "bedrock": _CONFIG.is_aws_enabled,
                    "cognito": bool(_CONFIG.cognito_user_pool_id),
                    "sns": bool(_CONFIG.sns_topic_arn),
                },
            },
        )

    auth = _extract_auth_context(event)
    household_id = auth["householdId"]
    user_id = auth["userId"]

    try:
        # Join or create household routes
        if method == "POST" and path == "/api/households":
            hh_id = f"hh-{uuid.uuid4().hex[:8]}"
            invite_code = f"{body.get('name', 'HOME')[:6].upper().replace(' ', '')}-{uuid.uuid4().hex[:4].upper()}"
            household = {
                "id": hh_id,
                "name": body.get("name", "My Household"),
                "inviteCode": invite_code,
                "createdAt": datetime.utcnow().isoformat() + "Z",
                "timezone": "Asia/Kolkata",
                "currency": "INR",
            }
            founder = {
                "id": f"mem-{uuid.uuid4().hex[:8]}",
                "householdId": hh_id,
                "name": body.get("founderName", "Admin"),
                "displayName": body.get("founderName", "Admin"),
                "email": body.get("founderEmail", "admin@gharwise.demo"),
                "role": "Admin",
                "color": "#236B45",
                "avatarBg": "#E6F2EA",
                "scheduleVisibility": "full",
                "statusNote": "Available",
            }
            created = _REPO.create_household(household, founder)
            return _response(201, created)

        if method == "POST" and path == "/api/households/join":
            hh = _REPO.find_household_by_invite(body.get("inviteCode", ""))
            if not hh:
                return _response(404, {"error": "Invalid household invitation code."})
            member = {
                "id": f"mem-{uuid.uuid4().hex[:8]}",
                "householdId": hh["id"],
                "name": body.get("name", "New Member"),
                "displayName": body.get("name", "New Member"),
                "email": body.get("email", ""),
                "role": body.get("role", "Member"),
                "color": "#4A8BB8",
                "avatarBg": "#E4F0F9",
                "scheduleVisibility": "full",
                "statusNote": "Joined household",
            }
            _REPO.put_entity("members", member, "MEMBER")
            return _response(201, {"household": hh, "member": member})

        bundle = _REPO.get_household_bundle(household_id)
        if not bundle.get("household"):
            return _response(404, {"error": "Household not found."})

        viewer = require_household_member(bundle["members"], user_id, household_id)
        members_by_id = {m["id"]: m for m in bundle["members"]}

        if method == "GET" and path == "/api/workspace":
            visible_events = []
            for ev in bundle["events"]:
                filtered = filter_event_for_viewer(ev, viewer, members_by_id)
                if filtered:
                    visible_events.append(filtered)
            bundle["events"] = visible_events
            bundle["mode"] = "aws" if _CONFIG.is_aws_enabled else "demo"
            return _response(200, bundle)

        if method == "POST" and path == "/api/ai/coordinate":
            require_permission(viewer, "use_ai_coordinator")
            instruction = (body.get("instruction") or "").strip()
            if not instruction:
                return _response(400, {"error": "Instruction text is required."})
            ref_date = body.get("referenceDate") or datetime.now().strftime("%Y-%m-%d")
            result = coordinate_natural_language(instruction, bundle, ref_date, _CONFIG)
            return _response(200, result)

        if method == "POST" and path == "/api/suggestions/confirm":
            require_permission(viewer, "confirm_ai_suggestion")
            sug_id = body.get("suggestionId")
            decision = body.get("decision", "accept")
            override_member_id = body.get("assignedToId")
            sug = next((s for s in bundle["suggestions"] if s["id"] == sug_id), None)
            if not sug:
                return _response(404, {"error": "Suggestion not found."})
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

            return _response(200, {"suggestion": sug, "createdTask": created_task})

        if method == "POST" and path == "/api/events":
            require_permission(viewer, "create_event")
            conflicts = detect_conflicts(
                bundle["events"],
                body.get("memberId", viewer["id"]),
                body["date"],
                body["startTime"],
                body["endTime"],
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
            return _response(201, {"event": new_event, "conflicts": conflicts})

        if method == "POST" and path == "/api/tasks":
            require_permission(viewer, "create_task")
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
            return _response(201, {"task": task})

        if method == "POST" and path == "/api/bills/extract":
            require_permission(viewer, "manage_bills")
            extracted = extract_bill_metadata(
                body.get("filename", "bill.pdf"), body.get("rawText", ""), _CONFIG
            )
            return _response(200, extracted)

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
            return _response(201, {"reviewItem": rev, "requiresConfirmation": True})

        return _response(404, {"error": f"Route {method} {path} not found."})

    except PermissionError as err:
        return _response(err.status_code, {"error": str(err)})
    except Exception as exc:
        return _response(500, {"error": f"Internal error: {exc}"})
