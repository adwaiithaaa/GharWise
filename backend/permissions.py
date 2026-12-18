"""Server-side Role-Based Access Control (RBAC), household isolation, and schedule visibility."""

from typing import Any, Dict, List, Optional

ROLE_PERMISSIONS: Dict[str, set] = {
    "Admin": {
        "manage_household",
        "invite_members",
        "manage_roles",
        "manage_integrations",
        "create_event",
        "edit_any_event",
        "delete_any_event",
        "create_task",
        "assign_any_task",
        "complete_task",
        "manage_groceries",
        "manage_bills",
        "manage_festivals",
        "use_ai_coordinator",
        "confirm_ai_suggestion",
        "view_parent_only_events",
    },
    "Parent": {
        "invite_members",
        "create_event",
        "edit_any_event",
        "delete_any_event",
        "create_task",
        "assign_any_task",
        "complete_task",
        "manage_groceries",
        "manage_bills",
        "manage_festivals",
        "use_ai_coordinator",
        "confirm_ai_suggestion",
        "view_parent_only_events",
    },
    "Member": {
        "create_event",
        "create_task",
        "complete_task",
        "manage_groceries",
        "manage_festivals",
        "use_ai_coordinator",
        "confirm_ai_suggestion",
    },
    "Child": {
        "complete_task",
        "manage_groceries",
        "use_ai_coordinator",
    },
}


class PermissionError(Exception):
    def __init__(self, message: str, status_code: int = 403):
        super().__init__(message)
        self.status_code = status_code


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_household_member(
    members: List[Dict[str, Any]], user_id: str, household_id: str
) -> Dict[str, Any]:
    """Verify the requesting user belongs to the target household."""
    for member in members:
        if member["id"] == user_id and member["householdId"] == household_id:
            return member
    raise PermissionError(
        "Access denied: user does not belong to this household.", status_code=403
    )


def require_permission(member: Dict[str, Any], permission: str) -> None:
    if not has_permission(member.get("role", ""), permission):
        raise PermissionError(
            f"Role '{member.get('role')}' does not have permission '{permission}'.",
            status_code=403,
        )


def filter_event_for_viewer(
    event: Dict[str, Any], viewer: Dict[str, Any], members_by_id: Dict[str, Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """Enforce individual schedule visibility preferences on the server side."""
    owner_id = event.get("memberId")
    owner = members_by_id.get(owner_id, {})
    is_owner = owner_id == viewer["id"]
    is_parent_or_admin = viewer.get("role") in ("Admin", "Parent")
    visibility = event.get("visibility") or owner.get("scheduleVisibility") or "full"

    if is_owner:
        return event

    if visibility == "private":
        return None

    if visibility == "parents_only":
        return event if is_parent_or_admin else None

    if visibility == "busy_only":
        redacted = dict(event)
        redacted["title"] = f"{owner.get('name', 'Member')} — Busy"
        redacted["location"] = None
        redacted["notes"] = "Details hidden by member privacy preference"
        redacted["isRedacted"] = True
        return redacted

    return event
