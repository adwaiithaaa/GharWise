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
        "manage_own_schedule",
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
        "manage_own_schedule",
    },
    "Member": {
        "create_event",
        "create_task",
        "complete_task",
        "manage_groceries",
        "manage_festivals",
        "use_ai_coordinator",
        "confirm_ai_suggestion",
        "manage_own_schedule",
    },
    "Child": {
        "complete_task",
        "manage_groceries",
        "use_ai_coordinator",
        "manage_own_schedule",
    },
}


def _effective_visibility(member_visibility: str, item_visibility: str, is_parent_or_admin: bool) -> str:
    values = {member_visibility or "full", item_visibility or "full"}
    if "private" in values:
        return "private"
    if "parents_only" in values and not is_parent_or_admin:
        return "parents_only"
    if "busy_only" in values:
        return "busy_only"
    if "parents_only" in values:
        return "parents_only"
    return "full"


class PermissionError(Exception):
    def __init__(self, message: str, status_code: int = 403):
        super().__init__(message)
        self.status_code = status_code


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_household_member(
    members: List[Dict[str, Any]],
    user_id: str,
    household_id: str,
    aws_mode: bool = False,
) -> Dict[str, Any]:
    """
    Verify the requesting user belongs to the target household.
    In AWS mode, strictly matches authenticated Cognito `sub` (`cognitoSub`) and never accepts
    internal/demo member IDs as an auth proof.
    """
    if not user_id:
        raise PermissionError(
            "Access denied: missing authenticated user identity.", status_code=401
        )
    for member in members:
        if member.get("householdId") != household_id:
            continue
        if aws_mode:
            if member.get("cognitoSub") == user_id:
                return member
        else:
            if member.get("cognitoSub") == user_id or member.get("id") == user_id:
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
    visibility = _effective_visibility(
        owner.get("scheduleVisibility") or "full",
        event.get("visibility") or "full",
        is_parent_or_admin,
    )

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


def filter_schedule_for_viewer(
    schedule: Dict[str, Any], viewer: Dict[str, Any], members_by_id: Dict[str, Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """
    Enforce personal schedule visibility while sharing coordination availability
    with authorized household members.
    """
    owner_id = schedule.get("memberId")
    owner = members_by_id.get(owner_id, {})
    is_owner = owner_id == viewer.get("id")
    is_parent_or_admin = viewer.get("role") in ("Admin", "Parent")
    visibility = _effective_visibility(
        owner.get("scheduleVisibility") or "full",
        schedule.get("visibility") or "full",
        is_parent_or_admin,
    )

    if is_owner:
        return schedule

    if visibility == "private":
        return None

    if visibility == "parents_only" and not is_parent_or_admin:
        return None

    status_label = "Available" if schedule.get("entryType") == "available" else "Busy"

    if visibility == "busy_only":
        redacted = dict(schedule)
        redacted["title"] = f"{owner.get('name', 'Member')} — {status_label}"
        redacted["notes"] = "Details hidden by member privacy preference"
        redacted["isRedacted"] = True
        return redacted

    return schedule
