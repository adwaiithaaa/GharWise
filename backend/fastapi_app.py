"""FastAPI backend for GharWise: Household Workspace, AI Coordinator, Gmail OAuth & Unified Inbox."""

import logging
import os
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel

from .config import load_config
from .coordinator import coordinate_natural_language, detect_conflicts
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
from .integrations import dispatch_notification, extract_bill_metadata
from .permissions import (
    PermissionError as GharPermissionError,
    filter_event_for_viewer,
    require_household_member,
    require_permission,
)
from .repository import HouseholdRepository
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
    bundle["gmailStatus"] = get_gmail_status(_REPO, _TOKEN_STORE, _CONFIG, x_household_id, x_demo_user_id)
    bundle["whatsappStatus"] = get_whatsapp_status(_REPO, _CONFIG, x_household_id)
    return bundle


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
    return coordinate_natural_language(payload.instruction, bundle, ref_date, _CONFIG)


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
        bundle["events"], target_member, payload.date, payload.startTime, payload.endTime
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
