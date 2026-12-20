"""FastAPI backend for GharWise: Household Workspace, AI Coordinator, Gmail OAuth & Unified Inbox."""

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel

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
from .gmail_service import (
    GmailAuthError,
    build_gmail_auth_url,
    disconnect_gmail,
    exchange_gmail_code,
    get_gmail_status,
    handle_pubsub_push,
    sync_gmail_messages,
)
from .inbox_pipeline import confirm_inbox_item
from .integrations import (
    BillIntegrationError,
    build_monthly_bills_breakdown,
    create_bill_presigned_download,
    create_bill_presigned_upload,
    delete_s3_bill_object,
    dispatch_notification,
    extract_bill_from_s3_ocr,
    extract_bill_metadata,
    save_or_dedupe_bill,
)
from .permissions import (
    PermissionError as GharPermissionError,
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
from .token_store import SecureTokenStore
from .whatsapp_service import (
    get_whatsapp_status,
    link_member_whatsapp_phone,
    process_whatsapp_webhook_payload,
    send_whatsapp_notification,
    verify_meta_signature,
)

logger = logging.getLogger("gharwise.api")

_CONFIG = load_config()
_REPO = HouseholdRepository(_CONFIG)
_TOKEN_STORE = SecureTokenStore(_CONFIG.token_encryption_key)

app = FastAPI(title="GharWise API", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CoordinateRequest(BaseModel):
    instruction: str
    referenceDate: Optional[str] = None
    conversationId: Optional[str] = None
    idempotencyKey: Optional[str] = None


class TaraMemoryRequest(BaseModel):
    scope: str = "personal"
    content: str
    category: Optional[str] = None


class TaraActionRequest(BaseModel):
    action: Dict[str, Any]
    decision: str = "confirm"
    idempotencyKey: Optional[str] = None


class SuggestionsScanRequest(BaseModel):
    referenceDate: Optional[str] = None
    horizonDays: Optional[int] = None


class InboxConfirmRequest(BaseModel):
    action: str  # add_to_calendar | create_task | edit | reject | mark_reviewed
    title: Optional[str] = None
    date: Optional[str] = None
    startTime: Optional[str] = None
    endTime: Optional[str] = None
    location: Optional[str] = None
    memberId: Optional[str] = None
    description: Optional[str] = None


class CreateEventRequest(BaseModel):
    title: str
    memberId: Optional[str] = None
    assignedToId: Optional[str] = None
    date: str
    startTime: str
    endTime: str
    category: str = "Family"
    location: str = ""
    recurrence: str = "none"
    reminderMinutes: int = 30
    visibility: str = "full"


class CreateTaskRequest(BaseModel):
    title: str
    assignedToId: Optional[str] = None
    dueDate: Optional[str] = None
    priority: str = "Medium"
    category: str = "Household"


def _resolve_viewer(household_id: str, user_id: str):
    bundle = _REPO.get_household_bundle(household_id)
    if not bundle.get("household"):
        raise HTTPException(status_code=404, detail="Household not found.")
    try:
        viewer = require_household_member(bundle["members"], user_id, household_id)
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))
    return bundle, viewer


def _require_perm(viewer: Dict[str, Any], perm: str):
    try:
        require_permission(viewer, perm)
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "GharWise FastAPI Backend",
        "mode": "aws" if _CONFIG.is_aws_enabled else "local",
        "integrations": {
            "gmailOAuthConfigured": _CONFIG.is_gmail_oauth_configured,
            "whatsappConfigured": _CONFIG.is_whatsapp_configured,
        },
    }


class LinkWhatsAppPhoneRequest(BaseModel):
    memberId: str
    phone: str


class WhatsAppNotifyRequest(BaseModel):
    memberId: str
    title: str
    message: str
    templateName: Optional[str] = None


def _jwt_sub_from_request(request: Request) -> Optional[str]:
    """Extract the Cognito `sub` from the Bearer JWT payload (local-dev
    convenience; signature verification is enforced by API Gateway in AWS
    mode). Returns None when absent or malformed."""
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    token = auth.split(" ", 1)[1].strip()
    try:
        import base64
        import json as _json

        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = _json.loads(base64.urlsafe_b64decode(payload.encode()))
        sub = claims.get("sub")
        return str(sub) if sub else None
    except Exception:
        return None


@app.delete("/api/account")
def delete_own_account(
    request: Request,
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    """Self-service account deletion. Identity comes from the verified JWT
    sub (or the demo header in local mode); the request never accepts a
    target user id."""
    identity = _jwt_sub_from_request(request) or x_demo_user_id
    try:
        return delete_account(_REPO, _CONFIG, identity)
    except AccountDeletionError as err:
        raise HTTPException(status_code=err.status_code, detail=err.message)


@app.get("/api/workspace")
def get_workspace(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    members_by_id = {m["id"]: m for m in bundle["members"]}
    bundle["events"] = [
        ev
        for ev in (filter_event_for_viewer(e, viewer, members_by_id) for e in bundle["events"])
        if ev is not None
    ]
    bundle["personalSchedules"] = [
        sc
        for sc in (
            filter_schedule_for_viewer(s, viewer, members_by_id)
            for s in bundle.get("personalSchedules", [])
        )
        if sc is not None
    ]
    bundle["notifications"] = [
        {**notification, "read": viewer["id"] in notification.get("readBy", [])}
        if isinstance(notification.get("readBy"), list)
        else notification
        for notification in bundle.get("notifications", [])
    ]
    bundle["currentMember"] = viewer
    bundle["gmailStatus"] = get_gmail_status(_REPO, _TOKEN_STORE, _CONFIG, x_household_id, x_demo_user_id)
    bundle["whatsappStatus"] = get_whatsapp_status(_REPO, _CONFIG, x_household_id)
    return bundle


@app.post("/api/notifications/read")
def mark_notifications_read(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    updated_count = 0
    for notification in bundle.get("notifications", []):
        read_by = list(notification.get("readBy") or [])
        if viewer["id"] not in read_by:
            read_by.append(viewer["id"])
            _REPO.put_entity("notifications", {**notification, "readBy": read_by}, "NOTIFICATION")
            updated_count += 1
    return {"updated": updated_count}


@app.patch("/api/profile")
async def update_profile(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    body = await request.json()
    display_name = str(body.get("displayName") or "").strip()
    if not display_name or len(display_name) > 80:
        raise HTTPException(status_code=400, detail="Display name must be 1 to 80 characters.")
    updated = {**viewer, "name": display_name, "displayName": display_name}
    updated["updatedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    _REPO.put_entity("members", updated, "MEMBER")
    return {"member": updated}


@app.patch("/api/profile/preferences")
async def update_profile_preferences(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    body = await request.json()
    preferences = body.get("preferences")
    if not isinstance(preferences, dict):
        raise HTTPException(status_code=400, detail="Preferences must be an object.")
    existing_prefs = dict(viewer.get("preferences") or {})
    date_format = preferences.get("dateFormat", existing_prefs.get("dateFormat", "DD/MM/YYYY"))
    time_format = preferences.get("timeFormat", existing_prefs.get("timeFormat", "12h"))
    notifications = preferences.get("notifications", existing_prefs.get("notifications", {}))
    if date_format not in {"DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"}:
        raise HTTPException(status_code=400, detail="Invalid date format.")
    if time_format not in {"12h", "24h"}:
        raise HTTPException(status_code=400, detail="Invalid time format.")
    allowed_notifications = {"taskAssignments", "calendarUpdates", "reminders"}
    if not isinstance(notifications, dict) or any(
        key not in allowed_notifications or not isinstance(value, bool)
        for key, value in notifications.items()
    ):
        raise HTTPException(status_code=400, detail="Invalid notification preferences.")

    if "preferredNickname" in preferences:
        raw_nick = preferences.get("preferredNickname")
        if raw_nick is not None and not isinstance(raw_nick, str):
            raise HTTPException(status_code=400, detail="Preferred nickname must be text.")
        preferred_nickname = (raw_nick or "").strip()
        if len(preferred_nickname) > 40:
            raise HTTPException(status_code=400, detail="Preferred nickname must be 40 characters or fewer.")
    else:
        preferred_nickname = str(existing_prefs.get("preferredNickname") or "").strip()

    if "taraIntroDone" in preferences:
        if not isinstance(preferences.get("taraIntroDone"), bool):
            raise HTTPException(status_code=400, detail="Invalid Tara onboarding flag.")
        tara_intro_done = bool(preferences.get("taraIntroDone"))
    else:
        tara_intro_done = bool(existing_prefs.get("taraIntroDone", False))

    if "taraMemoryEnabled" in preferences and not isinstance(preferences.get("taraMemoryEnabled"), bool):
        raise HTTPException(status_code=400, detail="Tara memory preference must be a boolean.")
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

    updated = dict(viewer)
    updated["preferences"] = next_prefs
    _REPO.put_entity("members", updated, "MEMBER")
    return {"member": updated}


@app.patch("/api/members/{member_id}")
async def update_household_member(
    member_id: str,
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    target = next((member for member in bundle["members"] if member.get("id") == member_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Household member not found.")
    body = await request.json()
    updated = dict(target)
    if "role" in body:
        if not has_permission(viewer.get("role", ""), "manage_roles"):
            raise HTTPException(status_code=403, detail="Only an Admin can change household roles.")
        role = body.get("role")
        if role not in {"Admin", "Parent", "Member", "Child"}:
            raise HTTPException(status_code=400, detail="Invalid household role.")
        if target.get("role") == "Admin" and role != "Admin":
            admin_count = sum(1 for member in bundle["members"] if member.get("role") == "Admin")
            if admin_count <= 1:
                raise HTTPException(status_code=409, detail="The household must keep at least one Admin.")
        updated["role"] = role
    if "scheduleVisibility" in body:
        if member_id != viewer["id"] and not has_permission(viewer.get("role", ""), "manage_roles"):
            raise HTTPException(status_code=403, detail="You can only change your own schedule visibility.")
        visibility = body.get("scheduleVisibility")
        if visibility not in {"full", "busy_only", "parents_only", "private"}:
            raise HTTPException(status_code=400, detail="Invalid schedule visibility.")
        updated["scheduleVisibility"] = visibility
    if not ({"role", "scheduleVisibility"} & set(body)):
        raise HTTPException(status_code=400, detail="No supported member fields were provided.")
    _REPO.put_entity("members", updated, "MEMBER")
    return {"member": updated}


@app.get("/api/schedules")
def list_schedules(
    memberId: Optional[str] = Query(default=None),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    members_by_id = {m["id"]: m for m in bundle["members"]}
    items = []
    for s in bundle.get("personalSchedules", []):
        if memberId and s.get("memberId") != memberId:
            continue
        filtered = filter_schedule_for_viewer(s, viewer, members_by_id)
        if filtered is not None:
            items.append(filtered)
    return {"schedules": items}


@app.get("/api/availability")
def get_availability_overview(
    date: Optional[str] = Query(default=None),
    startTime: str = Query(default="09:00"),
    endTime: str = Query(default="10:00"),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    import re as _re

    q_date = (date or datetime.now().strftime("%Y-%m-%d")).strip()
    try:
        datetime.strptime(q_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date parameter. Expected YYYY-MM-DD.")
    if not _re.match(r"^\d{2}:\d{2}$", startTime) or not _re.match(r"^\d{2}:\d{2}$", endTime) or startTime == endTime:
        raise HTTPException(status_code=400, detail="startTime and endTime must be distinct HH:MM times.")

    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    members_by_id = {m["id"]: m for m in bundle["members"]}
    visible_events = [
        ev
        for ev in (filter_event_for_viewer(e, viewer, members_by_id) for e in bundle["events"])
        if ev is not None
    ]
    visible_schedules = [
        sc
        for sc in (
            filter_schedule_for_viewer(s, viewer, members_by_id)
            for s in bundle.get("personalSchedules", [])
        )
        if sc is not None
    ]
    return build_household_availability_overview(
        bundle["members"],
        visible_events,
        visible_schedules,
        q_date,
        startTime,
        endTime,
        travel_buffer_mins=0,
    )


@app.post("/api/schedules", status_code=201)
async def create_schedule(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_own_schedule")
    body = await request.json()
    if body.get("memberId") and body.get("memberId") != viewer["id"]:
        raise HTTPException(
            status_code=403,
            detail="Access denied: you can only create personal schedule entries for yourself.",
        )
    normalized, err = validate_schedule_payload(body)
    if err or not normalized:
        raise HTTPException(status_code=400, detail=err or "Invalid schedule data.")
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    entry = {
        "id": f"sched-{uuid.uuid4().hex[:8]}",
        "householdId": x_household_id,
        "memberId": viewer["id"],
        "createdAt": now_iso,
        "updatedAt": now_iso,
        **normalized,
    }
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
    return {"schedule": entry, "conflicts": conflicts}


@app.patch("/api/schedules/{schedule_id}")
@app.put("/api/schedules/{schedule_id}")
async def update_schedule(
    schedule_id: str,
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_own_schedule")
    existing = next(
        (s for s in bundle.get("personalSchedules", []) if s.get("id") == schedule_id),
        None,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Personal schedule entry not found.")
    if existing.get("memberId") != viewer["id"]:
        raise HTTPException(
            status_code=403,
            detail="Access denied: you can only modify your own personal schedule entries.",
        )
    body = await request.json()
    if body.get("memberId") and body.get("memberId") != viewer["id"]:
        raise HTTPException(status_code=403, detail="Cannot reassign schedule ownership.")
    normalized, err = validate_schedule_payload(body, existing=existing)
    if err or not normalized:
        raise HTTPException(status_code=400, detail=err or "Invalid schedule data.")
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    updated = {
        "id": existing["id"],
        "householdId": x_household_id,
        "memberId": viewer["id"],
        "createdAt": existing.get("createdAt", now_iso),
        "updatedAt": now_iso,
        **normalized,
    }
    conflicts = detect_conflicts(
        bundle["events"],
        viewer["id"],
        updated["date"],
        updated["startTime"],
        updated["endTime"],
        travel_buffer_mins=0,
        personal_schedules=bundle.get("personalSchedules", []),
        exclude_schedule_id=schedule_id,
    )
    _REPO.put_entity("personalSchedules", updated, "SCHEDULE")
    return {"schedule": updated, "conflicts": conflicts}


@app.delete("/api/schedules/{schedule_id}")
def delete_schedule(
    schedule_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_own_schedule")
    existing = next(
        (s for s in bundle.get("personalSchedules", []) if s.get("id") == schedule_id),
        None,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Personal schedule entry not found.")
    if existing.get("memberId") != viewer["id"]:
        raise HTTPException(
            status_code=403,
            detail="Access denied: you can only delete your own personal schedule entries.",
        )
    _REPO.delete_entity("personalSchedules", x_household_id, schedule_id, "SCHEDULE")
    return {"deleted": True, "id": schedule_id}


@app.post("/api/ai/coordinate")
def ai_coordinate(
    payload: CoordinateRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "use_ai_coordinator")
    if not payload.instruction.strip():
        raise HTTPException(status_code=400, detail="Instruction text is required.")
    ref_date = payload.referenceDate or datetime.now().strftime("%Y-%m-%d")
    try:
        return coordinate_tara_request(
            _REPO,
            _CONFIG,
            payload.instruction,
            bundle,
            viewer,
            x_household_id,
            ref_date,
            payload.conversationId,
            payload.idempotencyKey,
        )
    except RateLimitExceeded as err:
        raise HTTPException(status_code=429, detail=str(err))
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.get("/api/tara/memories")
def tara_list_memories(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    del bundle
    try:
        return list_tara_memories(_REPO, _CONFIG, viewer, x_household_id)
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.post("/api/tara/memories")
def tara_create_memory(
    payload: TaraMemoryRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    try:
        return save_tara_memory(_REPO, _CONFIG, viewer, x_household_id, payload.scope, payload.content, payload.category)
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.post("/api/tara/actions/confirm")
def tara_confirm_action(
    payload: TaraActionRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    try:
        status, result = execute_tara_action_request(
            _REPO, _CONFIG, bundle, viewer, x_household_id,
            payload.action, payload.decision, payload.idempotencyKey or "",
        )
    except RateLimitExceeded as err:
        raise HTTPException(status_code=429, detail=str(err))
    if status >= 400:
        raise HTTPException(status_code=status, detail=result.get("error", "Tara could not apply this action."))
    return result


@app.patch("/api/tara/memories/{memory_id}")
def tara_update_memory(
    memory_id: str,
    payload: TaraMemoryRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    try:
        return save_tara_memory(_REPO, _CONFIG, viewer, x_household_id, payload.scope, payload.content, payload.category, memory_id)
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.delete("/api/tara/memories/{memory_id}")
def tara_delete_memory(
    memory_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    try:
        if not delete_tara_memory(_REPO, _CONFIG, viewer, x_household_id, memory_id):
            raise HTTPException(status_code=404, detail="Memory not found.")
        return {"deleted": True, "id": memory_id}
    except GharPermissionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.get("/api/tara/conversations")
def tara_list_conversations(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    user_key = resolve_user_key(viewer, _CONFIG.is_aws_enabled)
    return public_conversation_page(_REPO.list_conversations(user_key, x_household_id, limit, offset))


@app.get("/api/tara/conversations/{conversation_id}/turns")
def tara_list_conversation_turns(
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    user_key = resolve_user_key(viewer, _CONFIG.is_aws_enabled)
    if not _REPO.get_conversation(user_key, x_household_id, conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return public_turn_page(_REPO.list_conversation_turns(user_key, x_household_id, conversation_id, limit, offset))


@app.delete("/api/tara/conversations")
def tara_clear_conversations(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    user_key = resolve_user_key(viewer, _CONFIG.is_aws_enabled)
    return {"deleted": _REPO.clear_user_conversations(user_key, x_household_id)}


@app.delete("/api/tara/conversations/{conversation_id}")
def tara_delete_conversation(
    conversation_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    user_key = resolve_user_key(viewer, _CONFIG.is_aws_enabled)
    if not _REPO.delete_conversation(user_key, x_household_id, conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": True, "id": conversation_id}


@app.post("/api/ai/suggestions/scan")
def ai_suggestions_scan(
    payload: SuggestionsScanRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "use_ai_coordinator")
    members_by_id = {m["id"]: m for m in bundle["members"]}
    visible_events = [
        ev
        for ev in (filter_event_for_viewer(e, viewer, members_by_id) for e in bundle["events"])
        if ev is not None
    ]
    visible_schedules = [
        sc
        for sc in (
            filter_schedule_for_viewer(s, viewer, members_by_id)
            for s in bundle.get("personalSchedules", [])
        )
        if sc is not None
    ]
    ref_date = payload.referenceDate or datetime.now().strftime("%Y-%m-%d")
    horizon_days = max(1, min(30, int(payload.horizonDays or 14)))
    new_suggestions = scan_household_for_suggestions(
        bundle["members"],
        visible_events,
        bundle.get("tasks", []),
        visible_schedules,
        bundle.get("suggestions", []),
        ref_date,
        household_id=x_household_id,
        horizon_days=horizon_days,
    )
    for sug in new_suggestions:
        _REPO.put_entity("suggestions", sug, "SUGGESTION")
    return {
        "suggestions": new_suggestions,
        "created": len(new_suggestions),
        "scannedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


@app.post("/api/events", status_code=201)
def create_event(
    payload: CreateEventRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "create_event")
    target_member = payload.memberId or viewer["id"]
    conflicts = detect_conflicts(
        bundle["events"],
        target_member,
        payload.date,
        payload.startTime,
        payload.endTime,
        personal_schedules=bundle.get("personalSchedules", []),
    )
    new_event = {
        "id": f"evt-{uuid.uuid4().hex[:8]}",
        "householdId": x_household_id,
        "title": payload.title,
        "memberId": target_member,
        "assignedToId": payload.assignedToId or target_member,
        "date": payload.date,
        "startTime": payload.startTime,
        "endTime": payload.endTime,
        "category": payload.category,
        "location": payload.location,
        "recurrence": payload.recurrence,
        "reminderMinutes": payload.reminderMinutes,
        "visibility": payload.visibility,
        "status": "Confirmed",
    }
    _REPO.put_entity("events", new_event, "EVENT")
    return {"event": new_event, "conflicts": conflicts}


@app.patch("/api/events/{event_id}")
@app.put("/api/events/{event_id}")
async def update_event(
    event_id: str,
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    existing = next(
        (e for e in bundle.get("events", []) if e.get("id") == event_id),
        None,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Calendar event not found in household.")

    viewer_role = viewer.get("role", "")
    is_event_owner = (
        existing.get("memberId") == viewer["id"]
        or existing.get("assignedToId") == viewer["id"]
    )
    can_edit_any = has_permission(viewer_role, "edit_any_event")
    can_create_events = has_permission(viewer_role, "create_event")
    if not (can_edit_any or (can_create_events and is_event_owner)):
        raise HTTPException(
            status_code=403,
            detail="Access denied: you do not have permission to modify this event.",
        )

    body = await request.json()
    reassignment_keys = {"memberId", "assignedToId"}
    if reassignment_keys.intersection(body.keys()) and not can_edit_any:
        raise HTTPException(
            status_code=403,
            detail="Access denied: only Admin or Parent roles can reassign event ownership.",
        )

    merged, err = validate_event_update_payload(existing, body, bundle["members"])
    if err or not merged:
        raise HTTPException(status_code=400, detail=err or "Invalid event update data.")

    conflicts = []
    schedule_fields = {"memberId", "assignedToId", "date", "startTime", "endTime"}
    if schedule_fields.intersection(body.keys()):
        members_by_id = {m["id"]: m for m in bundle["members"]}
        visible_events = [
            ev
            for ev in (filter_event_for_viewer(e, viewer, members_by_id) for e in bundle["events"])
            if ev is not None
        ]
        visible_schedules = [
            sc
            for sc in (
                filter_schedule_for_viewer(s, viewer, members_by_id)
                for s in bundle.get("personalSchedules", [])
            )
            if sc is not None
        ]
        conflict_member_ids = {
            mid
            for mid in (merged.get("memberId"), merged.get("assignedToId"))
            if mid
        }
        deduped: Dict[str, Dict[str, Any]] = {}
        for mid in conflict_member_ids:
            for c in detect_conflicts(
                visible_events,
                mid,
                merged["date"],
                merged["startTime"],
                merged["endTime"],
                personal_schedules=visible_schedules,
                exclude_event_id=event_id,
            ):
                deduped[f"{c.get('source')}:{c.get('eventId')}"] = c
        conflicts = list(deduped.values())
        if conflicts:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "Event update rejected: the new schedule conflicts with existing commitments.",
                    "conflicts": conflicts,
                },
            )

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    merged["updatedAt"] = now_iso
    _REPO.put_entity("events", merged, "EVENT")
    return {"event": merged, "conflicts": conflicts}


@app.delete("/api/events/{event_id}")
def delete_event(
    event_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    existing = next((item for item in bundle["events"] if item.get("id") == event_id), None)
    if existing is None:
        raise HTTPException(status_code=404, detail="Calendar event not found in household.")
    is_owner = existing.get("memberId") == viewer["id"] or existing.get("assignedToId") == viewer["id"]
    if not (has_permission(viewer.get("role", ""), "delete_any_event") or (is_owner and has_permission(viewer.get("role", ""), "create_event"))):
        raise HTTPException(status_code=403, detail="Access denied: you do not have permission to delete this event.")
    if not _REPO.delete_entity("events", x_household_id, event_id, "EVENT"):
        raise HTTPException(status_code=404, detail="Calendar event not found in household.")
    return {"deleted": True, "eventId": event_id}


@app.post("/api/tasks", status_code=201)
def create_task(
    payload: CreateTaskRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "create_task")
    assignee = payload.assignedToId or viewer["id"]
    task = {
        "id": f"tsk-{uuid.uuid4().hex[:8]}",
        "householdId": x_household_id,
        "title": payload.title,
        "assignedToId": assignee,
        "createdById": viewer["id"],
        "dueDate": payload.dueDate or datetime.now().strftime("%Y-%m-%d"),
        "priority": payload.priority,
        "category": payload.category,
        "status": "Pending",
        "accepted": assignee == viewer["id"],
    }
    _REPO.put_entity("tasks", task, "TASK")
    return {"task": task}


@app.patch("/api/tasks/{task_id}")
@app.put("/api/tasks/{task_id}")
async def update_task(
    task_id: str,
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    existing = next(
        (t for t in bundle.get("tasks", []) if t.get("id") == task_id),
        None,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Task not found in household.")

    viewer_role = viewer.get("role", "")
    is_creator = existing.get("createdById") == viewer["id"]
    is_assignee = existing.get("assignedToId") == viewer["id"]
    can_assign_any = has_permission(viewer_role, "assign_any_task")
    if not (can_assign_any or is_creator or is_assignee):
        raise HTTPException(
            status_code=403,
            detail="Access denied: you do not have permission to modify this task.",
        )

    body = await request.json()
    if (
        "assignedToId" in body
        and str(body.get("assignedToId") or "") != str(existing.get("assignedToId") or "")
        and not can_assign_any
    ):
        raise HTTPException(
            status_code=403,
            detail="Access denied: only Admin or Parent roles can reassign tasks.",
        )

    merged, err = validate_task_update_payload(existing, body, bundle["members"])
    if err or not merged:
        raise HTTPException(status_code=400, detail=err or "Invalid task update data.")

    if (
        "assignedToId" in body
        and "accepted" not in body
        and merged.get("assignedToId") != existing.get("assignedToId")
    ):
        merged["accepted"] = False

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    merged["updatedAt"] = now_iso
    _REPO.put_entity("tasks", merged, "TASK")
    return {"task": merged}


@app.delete("/api/tasks/{task_id}")
def delete_task(
    task_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    existing = next((task for task in bundle.get("tasks", []) if task.get("id") == task_id), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Task not found in household.")

    is_creator = existing.get("createdById") == viewer["id"]
    is_assignee = existing.get("assignedToId") == viewer["id"]
    can_manage_any = has_permission(viewer.get("role", ""), "assign_any_task")
    if viewer.get("role") == "Child" or not (can_manage_any or is_creator or is_assignee):
        raise HTTPException(
            status_code=403,
            detail="Access denied: you do not have permission to delete this task.",
        )
    if not _REPO.delete_entity("tasks", x_household_id, task_id, "TASK"):
        raise HTTPException(status_code=404, detail="Task not found in household.")
    return {"deleted": True, "taskId": task_id}


@app.get("/api/groceries")
def list_groceries(
    category: Optional[str] = Query(default=None),
    purchased: Optional[str] = Query(default=None),
    assignedToId: Optional[str] = Query(default=None),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_groceries")
    items = list(bundle.get("groceries", []))
    if category and category.lower() != "all":
        items = [g for g in items if g.get("category") == category]
    if purchased and purchased.lower() in ("true", "false"):
        want = purchased.lower() == "true"
        items = [g for g in items if bool(g.get("purchased", False)) is want]
    if assignedToId and assignedToId.lower() != "all":
        if assignedToId.lower() == "unassigned":
            items = [g for g in items if not g.get("assignedToId")]
        else:
            items = [g for g in items if g.get("assignedToId") == assignedToId]
    return {"groceries": items}


@app.post("/api/groceries", status_code=201)
async def create_grocery(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    from fastapi.responses import JSONResponse

    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_groceries")
    body = await request.json()
    normalized, err = validate_grocery_payload(body, bundle["members"])
    if err or not normalized:
        raise HTTPException(status_code=400, detail=err or "Invalid grocery item data.")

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
        return JSONResponse(status_code=200, content={"grocery": merged_item, "duplicateMerged": True})

    new_grocery = {
        "id": f"grc-{uuid.uuid4().hex[:8]}",
        "householdId": x_household_id,
        **normalized,
        "addedById": viewer["id"],
        "createdById": viewer["id"],
        "createdAt": now_iso,
        "updatedAt": now_iso,
    }
    _REPO.put_entity("groceries", new_grocery, "GROCERY")
    return {"grocery": new_grocery, "duplicateMerged": False}


@app.patch("/api/groceries/{grocery_id}")
@app.put("/api/groceries/{grocery_id}")
async def update_grocery(
    grocery_id: str,
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_groceries")
    existing = next(
        (g for g in bundle.get("groceries", []) if g.get("id") == grocery_id),
        None,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Grocery item not found in household.")
    body = await request.json()
    normalized, err = validate_grocery_payload(body, bundle["members"], existing=existing)
    if err or not normalized:
        raise HTTPException(status_code=400, detail=err or "Invalid grocery update data.")

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    updated = {
        "id": existing["id"],
        "householdId": x_household_id,
        **normalized,
        "addedById": existing.get("addedById") or existing.get("createdById") or viewer["id"],
        "createdById": existing.get("createdById") or existing.get("addedById") or viewer["id"],
        "createdAt": existing.get("createdAt", now_iso),
        "updatedAt": now_iso,
    }
    _REPO.put_entity("groceries", updated, "GROCERY")
    return {"grocery": updated}


@app.delete("/api/groceries/{grocery_id}")
def delete_grocery(
    grocery_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_groceries")
    existing = next(
        (g for g in bundle.get("groceries", []) if g.get("id") == grocery_id),
        None,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Grocery item not found in household.")
    _REPO.delete_entity("groceries", x_household_id, grocery_id, "GROCERY")
    return {"deleted": True, "id": grocery_id}


@app.get("/api/bills")
def list_bills(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    household_bills = sorted(
        list(bundle.get("bills", [])),
        key=lambda b: (b.get("uploadedAt") or b.get("createdAt") or b.get("dueDate") or ""),
        reverse=True,
    )
    return {
        "bills": household_bills,
        "breakdown": build_monthly_bills_breakdown(household_bills),
    }


@app.post("/api/bills/upload-url")
async def bill_upload_url(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    body = await request.json()
    filename = (body.get("filename") or "").strip()
    if not filename:
        raise HTTPException(status_code=400, detail="Document filename is required.")
    raw_size = body.get("fileSize")
    file_size = int(raw_size) if raw_size is not None else None
    try:
        return create_bill_presigned_upload(
            x_household_id,
            filename=filename,
            content_type=body.get("contentType"),
            config=_CONFIG,
            file_size=file_size,
        )
    except BillIntegrationError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.post("/api/bills/process", status_code=201)
async def process_bill_document(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    from fastapi.responses import JSONResponse

    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    body = await request.json()
    s3_key = (body.get("s3Key") or "").strip()
    filename = (body.get("filename") or "").strip() or (s3_key.rsplit("/", 1)[-1] if s3_key else "")
    if not s3_key or not filename:
        raise HTTPException(status_code=400, detail="s3Key and filename are required.")

    try:
        extracted = extract_bill_from_s3_ocr(
            household_id=x_household_id,
            s3_key=s3_key,
            filename=filename,
            config=_CONFIG,
            content_type=body.get("contentType"),
        )
    except BillIntegrationError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))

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
        "householdId": x_household_id,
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
        _REPO, x_household_id, bundle.get("bills", []), candidate
    )
    updated_bills = [b for b in bundle.get("bills", []) if b.get("id") != saved_bill["id"]]
    updated_bills.insert(0, saved_bill)
    return JSONResponse(
        status_code=200 if deduped else 201,
        content={
            "bill": saved_bill,
            "duplicateMerged": deduped,
            "breakdown": build_monthly_bills_breakdown(updated_bills),
        },
    )


@app.get("/api/bills/{bill_id}/download-url")
def bill_download_url(
    bill_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    existing = next((b for b in bundle.get("bills", []) if b.get("id") == bill_id), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Bill document not found in household.")
    try:
        return create_bill_presigned_download(x_household_id, existing.get("s3Key", ""), _CONFIG)
    except BillIntegrationError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.patch("/api/bills/{bill_id}")
@app.put("/api/bills/{bill_id}")
async def update_bill(
    bill_id: str,
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    existing = next((b for b in bundle.get("bills", []) if b.get("id") == bill_id), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Bill document not found in household.")
    body = await request.json()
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
    return {
        "bill": updated_bill,
        "breakdown": build_monthly_bills_breakdown(updated_bills),
    }


@app.delete("/api/bills/{bill_id}")
def delete_bill(
    bill_id: str,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    existing = next((b for b in bundle.get("bills", []) if b.get("id") == bill_id), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Bill document not found in household.")
    if existing.get("s3Key"):
        delete_s3_bill_object(x_household_id, existing["s3Key"], _CONFIG)
    _REPO.delete_entity("bills", x_household_id, bill_id, "BILL")
    remaining = [b for b in bundle.get("bills", []) if b.get("id") != bill_id]
    return {"deleted": True, "id": bill_id, "breakdown": build_monthly_bills_breakdown(remaining)}


@app.post("/api/bills/extract")
async def extract_bill_demo(
    request: Request,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_bills")
    body = await request.json()
    try:
        return extract_bill_metadata(body.get("filename", "bill.pdf"), body.get("rawText", ""), _CONFIG)
    except BillIntegrationError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


# ==============================================================================
# PART 1: GMAIL OAUTH 2.0 & EMAIL RETRIEVAL ENDPOINTS
# ==============================================================================


@app.get("/api/integrations/gmail/status")
def gmail_status(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _resolve_viewer(x_household_id, x_demo_user_id)
    return get_gmail_status(_REPO, _TOKEN_STORE, _CONFIG, x_household_id, x_demo_user_id)


@app.get("/api/integrations/gmail/auth-url")
def gmail_auth_url(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_integrations")
    try:
        url = build_gmail_auth_url(_TOKEN_STORE, _CONFIG, x_household_id, x_demo_user_id)
        return {"authUrl": url}
    except GmailAuthError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.get("/api/integrations/gmail/callback")
def gmail_oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
    if error:
        return RedirectResponse(url=f"{_CONFIG.frontend_url}/?gmail=error&reason={error}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OAuth code or state.")
    try:
        result = exchange_gmail_code(_REPO, _TOKEN_STORE, _CONFIG, code, state)
        return RedirectResponse(
            url=f"{_CONFIG.frontend_url}/?gmail=connected&email={result.get('email', '')}"
        )
    except GmailAuthError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.post("/api/integrations/gmail/disconnect")
def gmail_disconnect(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_integrations")
    return disconnect_gmail(_REPO, _TOKEN_STORE, x_household_id, x_demo_user_id)


@app.post("/api/integrations/gmail/sync")
def gmail_sync(
    max_results: int = Query(default=12, ge=1, le=50),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "manage_integrations")
    try:
        return sync_gmail_messages(
            _REPO, _TOKEN_STORE, _CONFIG, x_household_id, x_demo_user_id, max_results=max_results
        )
    except GmailAuthError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err))


@app.post("/api/integrations/gmail/pubsub-push")
async def gmail_pubsub_push(request: Request):
    """Future Google Cloud Pub/Sub watch notification endpoint."""
    payload = await request.json()
    return handle_pubsub_push(payload)


# ==============================================================================
# PART 3: UNIFIED INBOX REVIEW QUEUE ENDPOINTS
# ==============================================================================


@app.get("/api/inbox")
def list_inbox_items(
    source: str = Query(default="all"),
    status: str = Query(default="all"),
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, _ = _resolve_viewer(x_household_id, x_demo_user_id)
    items = bundle.get("reviewQueue", [])
    if source != "all":
        items = [i for i in items if (i.get("sourceKey") or i.get("source", "").lower()).startswith(source.lower())]
    if status != "all":
        items = [i for i in items if i.get("status", "").lower() == status.lower()]
    return {"items": items}


@app.post("/api/inbox/{item_id}/confirm")
def confirm_inbox(
    item_id: str,
    payload: InboxConfirmRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "create_event")
    overrides = payload.model_dump(exclude={"action"}, exclude_none=True)
    try:
        return confirm_inbox_item(
            _REPO, bundle, viewer, item_id, payload.action, overrides=overrides, config=_CONFIG
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Inbox item not found in household.")
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


# ==============================================================================
# PART 2: WHATSAPP BUSINESS CLOUD API INTEGRATION ENDPOINTS
# ==============================================================================


@app.get("/api/integrations/whatsapp/status")
def whatsapp_status(
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _resolve_viewer(x_household_id, x_demo_user_id)
    return get_whatsapp_status(_REPO, _CONFIG, x_household_id)


@app.post("/api/integrations/whatsapp/link-phone")
def whatsapp_link_phone(
    payload: LinkWhatsAppPhoneRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    _, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    if payload.memberId != viewer["id"]:
        _require_perm(viewer, "manage_integrations")
    try:
        member = link_member_whatsapp_phone(_REPO, x_household_id, payload.memberId, payload.phone, verified=True)
        return {"member": member, "whatsappStatus": get_whatsapp_status(_REPO, _CONFIG, x_household_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="Target member not found in household.")


@app.get("/api/integrations/whatsapp/webhook")
def whatsapp_webhook_verify(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
):
    import hmac

    if (
        hub_mode == "subscribe"
        and _CONFIG.whatsapp_verify_token
        and hub_verify_token
        and hmac.compare_digest(hub_verify_token, _CONFIG.whatsapp_verify_token)
    ):
        return PlainTextResponse(content=hub_challenge or "", status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed.")


@app.post("/api/integrations/whatsapp/webhook")
async def whatsapp_webhook_receive(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=""),
):
    raw_body = await request.body()
    if not verify_meta_signature(raw_body, x_hub_signature_256 or "", _CONFIG.whatsapp_app_secret):
        raise HTTPException(status_code=401, detail="Invalid Meta webhook signature.")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload.")
    return process_whatsapp_webhook_payload(_REPO, _CONFIG, payload)


@app.post("/api/integrations/whatsapp/notify")
def whatsapp_send_notification(
    payload: WhatsAppNotifyRequest,
    x_household_id: str = Header(default="hh-sharma"),
    x_demo_user_id: str = Header(default="mem-adwaitha"),
):
    bundle, viewer = _resolve_viewer(x_household_id, x_demo_user_id)
    _require_perm(viewer, "create_task")
    target = next((m for m in bundle.get("members", []) if m["id"] == payload.memberId), None)
    if not target or not target.get("whatsappVerified") or not target.get("phone"):
        raise HTTPException(
            status_code=400,
            detail="Recipient member does not have a verified WhatsApp phone number.",
        )
    import time

    last_inbound = int(target.get("lastWhatsappInboundAt") or 0)
    within_24h = (int(time.time()) - last_inbound) < 86400
    return send_whatsapp_notification(
        _CONFIG,
        target["phone"],
        payload.title,
        payload.message,
        template_name=payload.templateName,
        within_24h_window=within_24h,
    )
