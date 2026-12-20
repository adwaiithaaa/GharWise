"""AWS API Gateway + Lambda handler enforcing Cognito JWT auth, household isolation & RBAC."""

import json
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from .account_deletion import AccountDeletionError, delete_account
from .config import load_config
from .coordinator import (
    build_household_availability_overview,
    detect_conflicts,
    validate_event_update_payload,
    validate_grocery_payload,
    validate_schedule_payload,
    validate_task_update_payload,
    scan_household_for_suggestions,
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
    has_permission,
    require_household_member,
    require_permission,
)
from .repository import HouseholdRepository
from .tara_service import (
    coordinate_tara_request,
    delete_tara_memory,
    execute_tara_action_request,
    list_tara_memories,
    public_conversation_page,
    public_turn_page,
    RateLimitExceeded,
    save_tara_memory,
)
from .tara_memory import resolve_user_key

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

    if requested_household_id:
        member = _REPO.get_household_member_by_sub(requested_household_id, user_id)
        if not member:
            raise PermissionError(
                "Access denied: user does not belong to this household.",
                status_code=403,
            )
        return requested_household_id

    memberships = _REPO.get_user_memberships(user_id)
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

        # Account deletion is identity-scoped (verified JWT sub only) and spans
        # every household membership, so it runs before household resolution.
        if method == "DELETE" and path == "/api/account":
            try:
                result = delete_account(
                    _REPO, _CONFIG, user_id, cognito_username=auth.get("email")
                )
            except AccountDeletionError as err:
                return _response(err.status_code, {"error": err.message, **err.extra}, event)
            return _response(200, result, event)

        if method == "POST" and path == "/api/households/invitations/preview":
            invite_code = str(body.get("inviteCode") or "").strip().upper()
            if not invite_code or len(invite_code) > 64:
                return _response(400, {"error": "Enter a valid household invitation code."}, event)
            household = _REPO.find_household_by_invite(invite_code)
            if not household:
                return _response(404, {"error": "This invitation code is invalid, expired, or revoked."}, event)
            return _response(200, {
                "householdName": household["name"],
                "householdId": household["id"],
                "inviteCode": invite_code,
                "expiresAt": household.get("inviteCodeExpiresAt"),
            }, event)

        # Create household route (uses verified Cognito subject & claims in AWS mode)
        if method == "POST" and path == "/api/households":
            hh_name = (body.get("name") or "").strip() or "My Household"
            hh_id = f"hh-{uuid.uuid4().hex}"
            invite_code = secrets.token_hex(16).upper()
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            invite_expires_at = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat().replace("+00:00", "Z")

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
                "inviteCodeExpiresAt": invite_expires_at,
                "inviteCodeStatus": "active",
                "createdAt": now_iso,
                "timezone": "Asia/Kolkata",
                "currency": "INR",
            }
            founder_prefs: Dict[str, Any] = {}
            try:
                existing_memberships = _REPO.get_user_memberships(user_id)
                for m in existing_memberships:
                    m_prefs = m.get("preferences")
                    if isinstance(m_prefs, dict):
                        if m_prefs.get("preferredNickname") and "preferredNickname" not in founder_prefs:
                            founder_prefs["preferredNickname"] = m_prefs["preferredNickname"]
                        if "taraIntroDone" in m_prefs and "taraIntroDone" not in founder_prefs:
                            founder_prefs["taraIntroDone"] = bool(m_prefs["taraIntroDone"])
            except Exception:
                founder_prefs = {}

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
                **({"preferences": {
                    "dateFormat": "DD/MM/YYYY",
                    "timeFormat": "12h",
                    "notifications": {"taskAssignments": True, "calendarUpdates": True, "reminders": True},
                    **founder_prefs,
                }} if founder_prefs else {}),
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
                return _response(404, {"error": "This invitation code is invalid, expired, or revoked."}, event)

            existing_member = _REPO.get_household_member_by_sub(hh["id"], user_id)
            if existing_member:
                return _response(200, {"household": hh, "member": existing_member, "alreadyMember": True}, event)

            requested_role = body.get("role", "Member")
            # AWS membership starts at Member. Elevated roles are granted later by an Admin.
            safe_role = "Member" if _CONFIG.is_aws_enabled else (
                requested_role if requested_role in _ALLOWED_JOIN_ROLES else "Member"
            )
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

            inherited_prefs: Dict[str, Any] = {}
            try:
                existing_memberships = _REPO.get_user_memberships(user_id)
                for m in existing_memberships:
                    m_prefs = m.get("preferences")
                    if isinstance(m_prefs, dict):
                        if m_prefs.get("preferredNickname") and "preferredNickname" not in inherited_prefs:
                            inherited_prefs["preferredNickname"] = m_prefs["preferredNickname"]
                        if "taraIntroDone" in m_prefs and "taraIntroDone" not in inherited_prefs:
                            inherited_prefs["taraIntroDone"] = bool(m_prefs["taraIntroDone"])
            except Exception:
                inherited_prefs = {}

            deterministic_member_id = "mem-" + uuid.uuid5(
                uuid.NAMESPACE_URL, f"gharwise:{hh['id']}:{user_id}"
            ).hex
            member = {
                "id": deterministic_member_id,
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
                **({"preferences": {
                    "dateFormat": "DD/MM/YYYY",
                    "timeFormat": "12h",
                    "notifications": {"taskAssignments": True, "calendarUpdates": True, "reminders": True},
                    **inherited_prefs,
                }} if inherited_prefs else {}),
            }
            joined_member = _REPO.join_household_member(hh["id"], member)
            return _response(201, {"household": hh, "member": joined_member, "alreadyMember": joined_member["id"] != member["id"]}, event)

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

        if method == "POST" and path == "/api/households/invitation-code/regenerate":
            require_permission(viewer, "manage_household")
            now = datetime.now(timezone.utc)
            invite_code = secrets.token_hex(16).upper()
            expires_at = (now + timedelta(days=30)).isoformat().replace("+00:00", "Z")
            updated_household = _REPO.regenerate_household_invite(household_id, invite_code, expires_at)
            return _response(200, {"household": updated_household}, event)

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
            bundle["notifications"] = [
                {**notification, "read": viewer["id"] in notification.get("readBy", [])}
                if isinstance(notification.get("readBy"), list)
                else notification
                for notification in bundle.get("notifications", [])
            ]
            bundle["currentMember"] = viewer
            bundle["mode"] = "aws" if _CONFIG.is_aws_enabled else "demo"
            return _response(200, bundle, event)

        if method == "PATCH" and path == "/api/profile":
            display_name = str(body.get("displayName") or "").strip()
            if not display_name or len(display_name) > 80:
                return _response(400, {"error": "Display name must be 1 to 80 characters."}, event)
            updated_member = dict(viewer)
            updated_member["name"] = display_name
            updated_member["displayName"] = display_name
            updated_member["updatedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            _REPO.put_entity("members", updated_member, "MEMBER")
            return _response(200, {"member": updated_member}, event)

        if method == "POST" and path == "/api/notifications/read":
            updated_count = 0
            for notification in bundle.get("notifications", []):
                read_by = list(notification.get("readBy") or [])
                if viewer["id"] not in read_by:
                    read_by.append(viewer["id"])
                    updated = {**notification, "readBy": read_by}
                    _REPO.put_entity("notifications", updated, "NOTIFICATION")
                    updated_count += 1
            return _response(200, {"updated": updated_count}, event)

        if method == "PATCH" and path == "/api/profile/preferences":
            preferences = body.get("preferences")
            if not isinstance(preferences, dict):
                return _response(400, {"error": "Preferences must be an object."}, event)
            existing_prefs = dict(viewer.get("preferences") or {})
            date_format = preferences.get("dateFormat", existing_prefs.get("dateFormat", "DD/MM/YYYY"))
            time_format = preferences.get("timeFormat", existing_prefs.get("timeFormat", "12h"))
            notifications = preferences.get("notifications", existing_prefs.get("notifications", {}))
            if date_format not in {"DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"}:
                return _response(400, {"error": "Invalid date format."}, event)
            if time_format not in {"12h", "24h"}:
                return _response(400, {"error": "Invalid time format."}, event)
            allowed_notifications = {"taskAssignments", "calendarUpdates", "reminders"}
            if not isinstance(notifications, dict) or any(
                key not in allowed_notifications or not isinstance(value, bool)
                for key, value in notifications.items()
            ):
                return _response(400, {"error": "Invalid notification preferences."}, event)

            if "preferredNickname" in preferences:
                raw_nick = preferences.get("preferredNickname")
                if raw_nick is not None and not isinstance(raw_nick, str):
                    return _response(400, {"error": "Preferred nickname must be text."}, event)
                preferred_nickname = (raw_nick or "").strip()
                if len(preferred_nickname) > 40:
                    return _response(400, {"error": "Preferred nickname must be 40 characters or fewer."}, event)
            else:
                preferred_nickname = str(existing_prefs.get("preferredNickname") or "").strip()

            if "taraIntroDone" in preferences:
                if not isinstance(preferences.get("taraIntroDone"), bool):
                    return _response(400, {"error": "Invalid Tara onboarding flag."}, event)
                tara_intro_done = bool(preferences.get("taraIntroDone"))
            else:
                tara_intro_done = bool(existing_prefs.get("taraIntroDone", False))

            if "taraMemoryEnabled" in preferences and not isinstance(preferences.get("taraMemoryEnabled"), bool):
                return _response(400, {"error": "Tara memory preference must be a boolean."}, event)
            tara_memory_enabled = bool(preferences.get("taraMemoryEnabled", existing_prefs.get("taraMemoryEnabled", True)))

            next_prefs: Dict[str, Any] = {
                "dateFormat": date_format,
                "timeFormat": time_format,
                "notifications": {key: bool(notifications.get(key, True)) for key in allowed_notifications},
            }
            if preferred_nickname:
                next_prefs["preferredNickname"] = preferred_nickname
            if tara_intro_done:
                next_prefs["taraIntroDone"] = True
            next_prefs["taraMemoryEnabled"] = tara_memory_enabled

            updated_member = dict(viewer)
            updated_member["preferences"] = next_prefs
            _REPO.put_entity("members", updated_member, "MEMBER")

            # Sync personal nickname & Tara intro status across this user's own memberships only
            if "preferredNickname" in preferences or "taraIntroDone" in preferences or "taraMemoryEnabled" in preferences:
                for other_member in _REPO.get_user_memberships(user_id):
                    if other_member.get("id") == viewer.get("id") and other_member.get("householdId") == household_id:
                        continue
                    if _CONFIG.is_aws_enabled and other_member.get("cognitoSub") != user_id:
                        continue
                    if not _CONFIG.is_aws_enabled and other_member.get("id") != viewer.get("id") and other_member.get("cognitoSub") != user_id:
                        continue
                    other_prefs = dict(other_member.get("preferences") or {
                        "dateFormat": "DD/MM/YYYY",
                        "timeFormat": "12h",
                        "notifications": {key: True for key in allowed_notifications},
                    })
                    if preferred_nickname:
                        other_prefs["preferredNickname"] = preferred_nickname
                    else:
                        other_prefs.pop("preferredNickname", None)
                    if tara_intro_done:
                        other_prefs["taraIntroDone"] = True
                    other_prefs["taraMemoryEnabled"] = tara_memory_enabled
                    synced_member = dict(other_member)
                    synced_member["preferences"] = other_prefs
                    _REPO.put_entity("members", synced_member, "MEMBER")

            return _response(200, {"member": updated_member}, event)

        if path.startswith("/api/members/") and method == "PATCH":
            member_id = path.split("/api/members/", 1)[1].strip("/")
            if not member_id or "/" in member_id:
                return _response(404, {"error": "Household member not found."}, event)
            target = members_by_id.get(member_id)
            if target is None:
                return _response(404, {"error": "Household member not found."}, event)
            updated_member = dict(target)
            if "role" in body:
                if not has_permission(viewer.get("role", ""), "manage_roles"):
                    return _response(403, {"error": "Only an Admin can change household roles."}, event)
                new_role = body.get("role")
                if new_role not in {"Admin", "Parent", "Member", "Child"}:
                    return _response(400, {"error": "Invalid household role."}, event)
                if target.get("role") == "Admin" and new_role != "Admin":
                    admin_count = sum(1 for member in bundle["members"] if member.get("role") == "Admin")
                    if admin_count <= 1:
                        return _response(409, {"error": "The household must keep at least one Admin."}, event)
                updated_member["role"] = new_role
            if "scheduleVisibility" in body:
                if member_id != viewer["id"] and not has_permission(viewer.get("role", ""), "manage_roles"):
                    return _response(403, {"error": "You can only change your own schedule visibility."}, event)
                visibility = body.get("scheduleVisibility")
                if visibility not in {"full", "busy_only", "parents_only", "private"}:
                    return _response(400, {"error": "Invalid schedule visibility."}, event)
                updated_member["scheduleVisibility"] = visibility
            if not ({"role", "scheduleVisibility"} & set(body)):
                return _response(400, {"error": "No supported member fields were provided."}, event)
            _REPO.put_entity("members", updated_member, "MEMBER")
            return _response(200, {"member": updated_member}, event)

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

        if path == "/api/tara/memories" and method == "GET":
            return _response(200, list_tara_memories(_REPO, _CONFIG, viewer, household_id), event)

        if path == "/api/tara/actions/confirm" and method == "POST":
            action = body.get("action")
            if not isinstance(action, dict):
                return _response(400, {"error": "A structured action is required."}, event)
            try:
                status, result = execute_tara_action_request(
                    _REPO,
                    _CONFIG,
                    bundle,
                    viewer,
                    household_id,
                    action,
                    str(body.get("decision") or "confirm"),
                    str(body.get("idempotencyKey") or ""),
                )
            except RateLimitExceeded as err:
                return _response(429, {"error": str(err)}, event)
            return _response(status, result, event)

        if path == "/api/tara/memories" and method == "POST":
            try:
                result = save_tara_memory(
                    _REPO, _CONFIG, viewer, household_id,
                    str(body.get("scope") or "personal"),
                    str(body.get("content") or ""),
                    body.get("category"),
                )
            except PermissionError as err:
                return _response(err.status_code, {"error": str(err)}, event)
            except ValueError as err:
                return _response(400, {"error": str(err)}, event)
            return _response(200, result, event)

        memory_prefix = "/api/tara/memories/"
        if path.startswith(memory_prefix) and method in ("PATCH", "DELETE"):
            memory_id = path[len(memory_prefix):].strip("/")
            if not memory_id or "/" in memory_id:
                return _response(404, {"error": "Memory not found."}, event)
            if method == "PATCH":
                try:
                    result = save_tara_memory(
                        _REPO, _CONFIG, viewer, household_id,
                        str(body.get("scope") or "personal"),
                        str(body.get("content") or ""),
                        body.get("category"), memory_id,
                    )
                except LookupError as err:
                    return _response(404, {"error": str(err)}, event)
                except PermissionError as err:
                    return _response(err.status_code, {"error": str(err)}, event)
                except ValueError as err:
                    return _response(400, {"error": str(err)}, event)
                return _response(200, result, event)
            try:
                if not delete_tara_memory(_REPO, _CONFIG, viewer, household_id, memory_id):
                    return _response(404, {"error": "Memory not found."}, event)
            except PermissionError as err:
                return _response(err.status_code, {"error": str(err)}, event)
            return _response(200, {"deleted": True, "id": memory_id}, event)

        if path == "/api/tara/conversations" and method == "GET":
            query = event.get("queryStringParameters") or {}
            try:
                limit = max(1, min(50, int(query.get("limit") or 20)))
                offset = max(0, int(query.get("offset") or 0))
            except (TypeError, ValueError):
                return _response(400, {"error": "Invalid conversation pagination."}, event)
            return _response(200, public_conversation_page(_REPO.list_conversations(resolve_user_key(viewer, _CONFIG.is_aws_enabled), household_id, limit, offset)), event)

        if path == "/api/tara/conversations" and method == "DELETE":
            count = _REPO.clear_user_conversations(resolve_user_key(viewer, _CONFIG.is_aws_enabled), household_id)
            return _response(200, {"deleted": count}, event)

        conversation_prefix = "/api/tara/conversations/"
        if path.startswith(conversation_prefix):
            remainder = path[len(conversation_prefix):].strip("/")
            if remainder.endswith("/turns") and method == "GET":
                conversation_id = remainder[:-len("/turns")].strip("/")
                user_key = resolve_user_key(viewer, _CONFIG.is_aws_enabled)
                if not _REPO.get_conversation(user_key, household_id, conversation_id):
                    return _response(404, {"error": "Conversation not found."}, event)
                query = event.get("queryStringParameters") or {}
                try:
                    limit = max(1, min(100, int(query.get("limit") or 50)))
                    offset = max(0, int(query.get("offset") or 0))
                except (TypeError, ValueError):
                    return _response(400, {"error": "Invalid conversation pagination."}, event)
                return _response(200, public_turn_page(_REPO.list_conversation_turns(user_key, household_id, conversation_id, limit, offset)), event)
            if method == "DELETE" and remainder and "/" not in remainder:
                deleted = _REPO.delete_conversation(resolve_user_key(viewer, _CONFIG.is_aws_enabled), household_id, remainder)
                if not deleted:
                    return _response(404, {"error": "Conversation not found."}, event)
                return _response(200, {"deleted": True, "id": remainder}, event)

        if method == "POST" and path == "/api/ai/coordinate":
            require_permission(viewer, "use_ai_coordinator")
            instruction = (body.get("instruction") or "").strip()
            if not instruction:
                return _response(400, {"error": "Instruction text is required."}, event)
            ref_date = body.get("referenceDate") or datetime.now().strftime("%Y-%m-%d")
            try:
                result = coordinate_tara_request(
                    _REPO,
                    _CONFIG,
                    instruction,
                    bundle,
                    viewer,
                    household_id,
                    ref_date,
                    body.get("conversationId"),
                    body.get("idempotencyKey"),
                )
            except RateLimitExceeded as err:
                return _response(429, {"error": str(err)}, event)
            except LookupError as err:
                return _response(404, {"error": str(err)}, event)
            except PermissionError as err:
                return _response(401, {"error": str(err)}, event)
            return _response(200, result, event)

        if method == "POST" and path == "/api/ai/suggestions/scan":
            require_permission(viewer, "use_ai_coordinator")
            try:
                horizon_days = int(body.get("horizonDays") or 14)
            except (TypeError, ValueError):
                horizon_days = 14
            horizon_days = max(1, min(30, horizon_days))
            ref_date = body.get("referenceDate") or datetime.now().strftime("%Y-%m-%d")

            members_by_id_scan = {m["id"]: m for m in bundle["members"]}
            visible_events = [
                filtered
                for filtered in (
                    filter_event_for_viewer(e, viewer, members_by_id_scan)
                    for e in bundle.get("events", [])
                )
                if filtered is not None
            ]
            visible_schedules = [
                filtered
                for filtered in (
                    filter_schedule_for_viewer(s, viewer, members_by_id_scan)
                    for s in bundle.get("personalSchedules", [])
                )
                if filtered is not None
            ]
            new_suggestions = scan_household_for_suggestions(
                bundle["members"],
                visible_events,
                bundle.get("tasks", []),
                visible_schedules,
                bundle.get("suggestions", []),
                ref_date,
                household_id=household_id,
                horizon_days=horizon_days,
            )
            for sug in new_suggestions:
                _REPO.put_entity("suggestions", sug, "SUGGESTION")
            return _response(
                200,
                {
                    "suggestions": new_suggestions,
                    "created": len(new_suggestions),
                    "scannedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                },
                event,
            )

        if method == "POST" and path == "/api/suggestions/confirm":
            require_permission(viewer, "confirm_ai_suggestion")
            sug_id = body.get("suggestionId")
            decision = body.get("decision", "accept")
            override_member_id = body.get("assignedToId")
            sug = next((s for s in bundle["suggestions"] if s["id"] == sug_id), None)
            if not sug:
                return _response(404, {"error": "Suggestion not found."}, event)
            assignee_id = override_member_id or sug["recommendedMemberId"]
            if decision in ("accept", "modify") and assignee_id not in members_by_id:
                return _response(400, {"error": "Assignee does not belong to this household."}, event)
            if decision in ("accept", "modify") and assignee_id != viewer["id"]:
                if not has_permission(viewer["role"], "assign_any_task"):
                    return _response(403, {"error": "Access denied: you cannot reassign this suggestion."}, event)
            if decision in ("accept", "modify") and sug.get("relatedEventId"):
                related_for_auth = next((e for e in bundle.get("events", []) if e.get("id") == sug["relatedEventId"]), None)
                if related_for_auth and not has_permission(viewer["role"], "edit_any_event"):
                    return _response(403, {"error": "Access denied: you cannot reassign this event."}, event)
            sug["status"] = "accepted" if decision in ("accept", "modify") else "rejected"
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

            updated_event = None
            if decision in ("accept", "modify") and sug.get("relatedEventId"):
                related = next(
                    (e for e in bundle.get("events", []) if e.get("id") == sug["relatedEventId"]),
                    None,
                )
                if related is not None:
                    related = dict(related)
                    related["assignedToId"] = assignee_id
                    if related.get("status") == "Needs Driver":
                        related["status"] = "Confirmed"
                    _REPO.put_entity("events", related, "EVENT")
                    updated_event = related

            return _response(
                200,
                {"suggestion": sug, "createdTask": created_task, "updatedEvent": updated_event},
                event,
            )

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

        if path.startswith("/api/events/") and method in ("PATCH", "PUT", "DELETE"):
            event_id = path.split("/api/events/", 1)[1].strip("/")
            if not event_id or "/" in event_id:
                return _response(404, {"error": "Calendar event not found."}, event)
            existing_event = next(
                (e for e in bundle.get("events", []) if e.get("id") == event_id),
                None,
            )
            if not existing_event:
                return _response(404, {"error": "Calendar event not found in household."}, event)

            if method == "DELETE":
                is_owner = existing_event.get("memberId") == viewer["id"] or existing_event.get("assignedToId") == viewer["id"]
                if not (has_permission(viewer.get("role", ""), "delete_any_event") or (is_owner and has_permission(viewer.get("role", ""), "create_event"))):
                    return _response(403, {"error": "Access denied: you do not have permission to delete this event."}, event)
                if not _REPO.delete_entity("events", household_id, event_id, "EVENT"):
                    return _response(404, {"error": "Calendar event not found in household."}, event)
                return _response(200, {"deleted": True, "eventId": event_id}, event)

            viewer_role = viewer.get("role", "")
            is_event_owner = (
                existing_event.get("memberId") == viewer["id"]
                or existing_event.get("assignedToId") == viewer["id"]
            )
            can_edit_any = has_permission(viewer_role, "edit_any_event")
            can_create_events = has_permission(viewer_role, "create_event")
            if not (can_edit_any or (can_create_events and is_event_owner)):
                return _response(
                    403,
                    {"error": "Access denied: you do not have permission to modify this event."},
                    event,
                )

            reassignment_keys = {"memberId", "assignedToId"}
            if reassignment_keys.intersection(body.keys()) and not can_edit_any:
                return _response(
                    403,
                    {"error": "Access denied: only Admin or Parent roles can reassign event ownership."},
                    event,
                )

            merged_event, err = validate_event_update_payload(
                existing_event, body, bundle["members"]
            )
            if err or not merged_event:
                return _response(400, {"error": err or "Invalid event update data."}, event)

            conflicts = []
            schedule_fields = {"memberId", "assignedToId", "date", "startTime", "endTime"}
            if schedule_fields.intersection(body.keys()):
                visible_events = [
                    filtered
                    for filtered in (
                        filter_event_for_viewer(e, viewer, members_by_id)
                        for e in bundle.get("events", [])
                    )
                    if filtered is not None
                ]
                visible_schedules = [
                    filtered
                    for filtered in (
                        filter_schedule_for_viewer(s, viewer, members_by_id)
                        for s in bundle.get("personalSchedules", [])
                    )
                    if filtered is not None
                ]
                conflict_member_ids = {
                    mid
                    for mid in (merged_event.get("memberId"), merged_event.get("assignedToId"))
                    if mid
                }
                deduped: Dict[str, Dict[str, Any]] = {}
                for mid in conflict_member_ids:
                    for c in detect_conflicts(
                        visible_events,
                        mid,
                        merged_event["date"],
                        merged_event["startTime"],
                        merged_event["endTime"],
                        personal_schedules=visible_schedules,
                        exclude_event_id=event_id,
                    ):
                        deduped[f"{c.get('source')}:{c.get('eventId')}"] = c
                conflicts = list(deduped.values())
                if conflicts:
                    return _response(
                        409,
                        {
                            "error": "Event update rejected: the new schedule conflicts with existing commitments.",
                            "conflicts": conflicts,
                        },
                        event,
                    )

            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            merged_event["updatedAt"] = now_iso
            _REPO.put_entity("events", merged_event, "EVENT")
            return _response(200, {"event": merged_event, "conflicts": conflicts}, event)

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

        if path.startswith("/api/tasks/") and method in ("PATCH", "PUT"):
            task_id = path.split("/api/tasks/", 1)[1].strip("/")
            if not task_id or "/" in task_id:
                return _response(404, {"error": "Task not found."}, event)
            existing_task = next(
                (t for t in bundle.get("tasks", []) if t.get("id") == task_id),
                None,
            )
            if not existing_task:
                return _response(404, {"error": "Task not found in household."}, event)

            viewer_role = viewer.get("role", "")
            is_creator = existing_task.get("createdById") == viewer["id"]
            is_assignee = existing_task.get("assignedToId") == viewer["id"]
            can_assign_any = has_permission(viewer_role, "assign_any_task")
            if not (can_assign_any or is_creator or is_assignee):
                return _response(
                    403,
                    {"error": "Access denied: you do not have permission to modify this task."},
                    event,
                )

            if (
                "assignedToId" in body
                and str(body.get("assignedToId") or "") != str(existing_task.get("assignedToId") or "")
                and not can_assign_any
            ):
                return _response(
                    403,
                    {"error": "Access denied: only Admin or Parent roles can reassign tasks."},
                    event,
                )

            merged_task, err = validate_task_update_payload(
                existing_task, body, bundle["members"]
            )
            if err or not merged_task:
                return _response(400, {"error": err or "Invalid task update data."}, event)

            if (
                "assignedToId" in body
                and "accepted" not in body
                and merged_task.get("assignedToId") != existing_task.get("assignedToId")
            ):
                merged_task["accepted"] = False

            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            merged_task["updatedAt"] = now_iso
            _REPO.put_entity("tasks", merged_task, "TASK")
            return _response(200, {"task": merged_task}, event)

        if path.startswith("/api/tasks/") and method == "DELETE":
            task_id = path.split("/api/tasks/", 1)[1].strip("/")
            if not task_id or "/" in task_id:
                return _response(404, {"error": "Task not found."}, event)
            existing_task = next(
                (task for task in bundle.get("tasks", []) if task.get("id") == task_id),
                None,
            )
            if existing_task is None:
                return _response(404, {"error": "Task not found in household."}, event)

            is_creator = existing_task.get("createdById") == viewer["id"]
            is_assignee = existing_task.get("assignedToId") == viewer["id"]
            can_manage_any = has_permission(viewer.get("role", ""), "assign_any_task")
            if viewer.get("role") == "Child" or not (can_manage_any or is_creator or is_assignee):
                return _response(
                    403,
                    {"error": "Access denied: you do not have permission to delete this task."},
                    event,
                )
            if not _REPO.delete_entity("tasks", household_id, task_id, "TASK"):
                return _response(404, {"error": "Task not found in household."}, event)
            return _response(200, {"deleted": True, "taskId": task_id}, event)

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
