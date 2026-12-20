"""Authenticated orchestration for Tara household context and conversations."""

from __future__ import annotations

from datetime import datetime, timezone
from collections import deque
from threading import Lock
import time
from typing import Any, Dict, Optional

from .coordinator import coordinate_natural_language, detect_conflicts
from .integrations import dispatch_notification
from .permissions import (
    PermissionError as GharPermissionError,
    filter_event_for_viewer,
    filter_schedule_for_viewer,
    has_permission,
)
from .tara_context import build_household_context
from .tara_context import sanitize_untrusted_text
from .tara_memory import (
    build_conversation_context,
    check_memory_safety,
    filter_active_memories,
    infer_memory_category,
    new_conversation_record,
    new_conversation_turn,
    normalize_memory_key,
    resolve_user_key,
    upsert_memory,
)
from .tara_engine import execute_confirmed_action

_RATE_LOCK = Lock()
_RATE_BUCKETS: Dict[str, deque[float]] = {}


class RateLimitExceeded(Exception):
    pass


def _check_rate_limit(user_key: str, household_id: str, operation: str, limit: int, window_seconds: int = 60) -> None:
    now = time.monotonic()
    key = f"{operation}:{household_id}:{user_key}"
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS.setdefault(key, deque())
        while bucket and now - bucket[0] >= window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            raise RateLimitExceeded("Tara is receiving requests too quickly. Please wait a moment and try again.")
        bucket.append(now)


def coordinate_tara_request(
    repo: Any,
    config: Any,
    instruction: str,
    bundle: Dict[str, Any],
    viewer: Dict[str, Any],
    household_id: str,
    reference_date: str,
    conversation_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Load only owner-scoped conversation/memory state, run deterministic coordination, persist a turn."""
    user_key = resolve_user_key(viewer, bool(getattr(config, "is_aws_enabled", False)))
    if not user_key:
        raise GharPermissionError("Authenticated user identity is unavailable.", status_code=401)
    conversational_memory_enabled = bool((viewer.get("preferences") or {}).get("taraMemoryEnabled", True))
    if idempotency_key:
        cached = repo.get_idempotency_record(user_key, household_id, idempotency_key)
        if cached and isinstance(cached.get("response"), dict):
            return dict(cached["response"])
    _check_rate_limit(user_key, household_id, "coordinate", 30)

    conversation = None
    if conversational_memory_enabled and conversation_id:
        conversation = repo.get_conversation(user_key, household_id, conversation_id)
        if not conversation:
            raise LookupError("Conversation not found.")
        expires_at = str(conversation.get("expiresAt") or "")
        if expires_at and expires_at < datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"):
            repo.delete_conversation(user_key, household_id, conversation_id)
            conversation = None
            conversation_id = None

    if conversational_memory_enabled and conversation is None:
        conversation = new_conversation_record(
            household_id,
            user_key,
            str(viewer.get("id") or ""),
            title=instruction[:70],
        )
        conversation_id = conversation["id"]
        repo.put_conversation(conversation)

    page = repo.list_conversation_turns(user_key, household_id, conversation_id, limit=100, offset=0) if conversation_id else {"turns": []}
    conversation_context = build_conversation_context(conversation, page.get("turns", [])) if conversational_memory_enabled else {}
    personal_memories = _user_memories_for_household(repo, user_key, household_id)
    shared_memories = repo.list_household_memories(household_id)
    coord_bundle = dict(bundle)
    # Bills and extracted document metadata follow the app's existing bill permission.
    # Keep them out of deterministic reasoning and the Gemini context for other roles.
    if not has_permission(str(viewer.get("role") or "Member"), "manage_bills"):
        coord_bundle["bills"] = []
    structured_context = build_household_context(
        coord_bundle,
        viewer,
        reference_date,
        user_memories=personal_memories,
        household_memories=shared_memories,
        conversation_context=conversation_context,
    )
    members_by_id = {member.get("id"): member for member in bundle.get("members", [])}
    coord_bundle["events"] = [
        visible
        for event in bundle.get("events", [])
        if (visible := filter_event_for_viewer(event, viewer, members_by_id)) is not None
    ]
    coord_bundle["personalSchedules"] = [
        visible
        for schedule in bundle.get("personalSchedules", [])
        if (visible := filter_schedule_for_viewer(schedule, viewer, members_by_id)) is not None
    ]
    result = coordinate_natural_language(
        instruction,
        coord_bundle,
        reference_date,
        config,
        viewer=viewer,
        conversation_context=conversation_context,
        user_memories=personal_memories,
        household_memories=shared_memories,
        structured_context=structured_context,
        repo=repo,
        user_key=user_key,
        household_id=household_id,
        can_manage_household_memory=has_permission(str(viewer.get("role") or "Member"), "manage_household"),
    )
    if not conversational_memory_enabled:
        result["conversationMemoryDisabled"] = True
        return result
    result["conversationId"] = conversation_id

    referenced_entity: Dict[str, Any] = {}
    action = result.get("proposedAction") or {}
    if action.get("eventId") or action.get("taskId"):
        referenced_entity = {
            "type": "event" if action.get("eventId") else "task",
            "id": action.get("eventId") or action.get("taskId"),
            "title": action.get("title", ""),
        }
    turn = new_conversation_turn(
        conversation_id,
        household_id,
        user_key,
        instruction,
        result,
        referenced_entity=referenced_entity or None,
    )
    repo.put_conversation_turn(turn)
    updated_conversation = {
        **conversation,
        "turnCount": int(conversation.get("turnCount") or 0) + 1,
        "updatedAt": turn["createdAt"],
        "expiresAt": turn["expiresAt"],
        "lastReferencedEntity": referenced_entity or conversation.get("lastReferencedEntity") or {},
        "summary": build_conversation_context(conversation, [*page.get("turns", []), turn])["summary"],
    }
    repo.put_conversation(updated_conversation)
    if idempotency_key:
        repo.put_idempotency_record(user_key, household_id, idempotency_key, result)
    return result


def list_tara_memories(repo: Any, config: Any, viewer: Dict[str, Any], household_id: str) -> Dict[str, Any]:
    user_key = resolve_user_key(viewer, bool(getattr(config, "is_aws_enabled", False)))
    if not user_key:
        raise GharPermissionError("Authenticated user identity is unavailable.", status_code=401)
    return {
        "personal": [_public_memory(item) for item in filter_active_memories(_user_memories_for_household(repo, user_key, household_id))],
        "household": [_public_memory(item) for item in filter_active_memories(repo.list_household_memories(household_id))],
        "canManageHousehold": has_permission(str(viewer.get("role") or "Member"), "manage_household"),
    }


def save_tara_memory(
    repo: Any,
    config: Any,
    viewer: Dict[str, Any],
    household_id: str,
    scope: str,
    content: str,
    category: Optional[str] = None,
    memory_id: Optional[str] = None,
) -> Dict[str, Any]:
    user_key = resolve_user_key(viewer, bool(getattr(config, "is_aws_enabled", False)))
    if not user_key:
        raise PermissionError("Authenticated user identity is unavailable.")
    if scope not in ("personal", "household"):
        raise ValueError("Memory scope must be personal or household.")
    if scope == "household" and not has_permission(str(viewer.get("role") or "Member"), "manage_household"):
        raise GharPermissionError("You do not have permission to edit shared household memories.", status_code=403)
    content = sanitize_untrusted_text(content, 260)
    safety_error = check_memory_safety(content)
    if safety_error:
        raise ValueError(safety_error)
    current = _user_memories_for_household(repo, user_key, household_id) if scope == "personal" else repo.list_household_memories(household_id)
    if memory_id:
        target = next((item for item in current if item.get("id") == memory_id), None)
        if not target:
            raise LookupError("Memory not found.")
        if category:
            allowed = {"preference", "routine", "communication_style", "task_preference", "planning_habit", "fact"} if scope == "personal" else {"routine", "shopping_pattern", "responsibility_rule", "family_activity", "preference", "fact"}
            if category not in allowed:
                raise ValueError("Invalid memory category.")
        updated = {
            **target,
            "content": content,
            "normalizedKey": normalize_memory_key(content),
            "category": category or infer_memory_category(content, scope),
            "factStatus": "confirmed",
            "source": "user_edit",
            "updatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
    else:
        updated, _, error = upsert_memory(
            current,
            scope=scope,
            content=content,
            user_key=user_key,
            household_id=household_id,
            member_id=str(viewer.get("id") or ""),
            member_name=str(viewer.get("name") or "Member"),
            category=category,
            source="user_settings",
        )
        if error or not updated:
            raise ValueError(error or "Could not save memory.")
    if scope == "personal":
        repo.put_user_memory(user_key, updated)
    else:
        repo.put_household_memory(household_id, updated)
    return {"memory": _public_memory(updated)}


def delete_tara_memory(repo: Any, config: Any, viewer: Dict[str, Any], household_id: str, memory_id: str) -> bool:
    user_key = resolve_user_key(viewer, bool(getattr(config, "is_aws_enabled", False)))
    if not user_key:
        raise GharPermissionError("Authenticated user identity is unavailable.", status_code=401)
    personal = repo.get_user_memory(user_key, memory_id)
    if personal and personal.get("householdId") == household_id:
        return repo.delete_user_memory(user_key, memory_id)
    shared = repo.get_household_memory(household_id, memory_id)
    if not shared:
        return False
    if not has_permission(str(viewer.get("role") or "Member"), "manage_household"):
        raise GharPermissionError("You do not have permission to delete shared household memories.", status_code=403)
    return repo.delete_household_memory(household_id, memory_id)


def execute_tara_action_request(
    repo: Any,
    config: Any,
    bundle: Dict[str, Any],
    viewer: Dict[str, Any],
    household_id: str,
    action: Dict[str, Any],
    decision: str,
    idempotency_key: str,
) -> tuple[int, Dict[str, Any]]:
    user_key = resolve_user_key(viewer, bool(getattr(config, "is_aws_enabled", False)))
    if not user_key:
        return 401, {"error": "Authenticated user identity is unavailable."}
    if decision not in ("confirm", "cancel"):
        return 400, {"error": "Decision must be confirm or cancel."}
    if decision != "cancel" and (not idempotency_key or len(idempotency_key) > 120):
        return 400, {"error": "A valid idempotency key is required to confirm an action."}
    if idempotency_key:
        cached = repo.get_idempotency_record(user_key, household_id, idempotency_key)
        if cached and isinstance(cached.get("response"), dict):
            return 200, dict(cached["response"])
    _check_rate_limit(user_key, household_id, "action", 40)

    members_by_id = {member.get("id"): member for member in bundle.get("members", [])}
    visible_bundle = dict(bundle)
    visible_bundle["events"] = [
        visible
        for event in bundle.get("events", [])
        if (visible := filter_event_for_viewer(event, viewer, members_by_id)) is not None
    ]
    visible_bundle["personalSchedules"] = [
        visible
        for schedule in bundle.get("personalSchedules", [])
        if (visible := filter_schedule_for_viewer(schedule, viewer, members_by_id)) is not None
    ]
    status, result = execute_confirmed_action(
        repo,
        config,
        visible_bundle,
        viewer,
        members_by_id,
        action if isinstance(action, dict) else {},
        decision,
        user_key,
        detect_conflicts,
        dispatch_notification,
        user_memories=_user_memories_for_household(repo, user_key, household_id),
        household_memories=repo.list_household_memories(household_id),
    )
    if status == 200 and result.get("applied") and idempotency_key:
        repo.put_idempotency_record(user_key, household_id, idempotency_key, result)
    return status, result


def _public_memory(item: Dict[str, Any]) -> Dict[str, Any]:
    allowed = (
        "id", "scope", "category", "content", "factStatus", "confidence",
        "source", "createdAt", "updatedAt", "lastUsedAt", "expiresAt",
        "relevanceScore", "createdByName",
    )
    return {key: item[key] for key in allowed if key in item}


def public_conversation_page(page: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "conversations": [
            {key: row[key] for key in ("id", "title", "turnCount", "createdAt", "updatedAt") if key in row}
            for row in page.get("conversations", [])
        ],
        "total": int(page.get("total") or 0),
        "nextOffset": page.get("nextOffset"),
    }


def _user_memories_for_household(repo: Any, user_key: str, household_id: str) -> list[Dict[str, Any]]:
    return [
        item for item in repo.list_user_memories(user_key)
        if item.get("householdId") == household_id
    ]


def public_turn_page(page: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "turns": [
            {key: row[key] for key in (
                "id", "conversationId", "userMessage", "taraReply", "intent",
                "taraExpression", "responsePayload", "createdAt",
            ) if key in row}
            for row in page.get("turns", [])
        ],
        "total": int(page.get("total") or 0),
        "nextOffset": page.get("nextOffset"),
    }

