"""Secure self-service account deletion workflow.

Deletes a user's personal account data and household memberships while
preserving all shared household records. Cognito and DynamoDB are not a
single atomic transaction, so the workflow is ordered and retry-safe:

1. Validate household safety (admin transfer / sole-member guards) BEFORE
   mutating anything.
2. Anonymise the member record in every household (removes PII and the
   cognitoSub -> GSI1 membership linkage) and delete the member's personal
   schedules. Shared events, tasks, bills, groceries and documents are
   never touched.
3. Delete the Cognito user last. If this fails, the DynamoDB side is
   already anonymised; a repeated request skips straight to the Cognito
   step, so retries converge safely.
"""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("gharwise.account")

ANONYMIZED_MEMBER_NAME = "Deleted Member"


class AccountDeletionError(Exception):
    """Raised when account deletion is blocked or partially fails."""

    def __init__(self, message: str, status_code: int = 400, **extra: Any):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.extra = extra


def _anonymise_member(member: Dict[str, Any]) -> Dict[str, Any]:
    """Strip personal data while keeping the member id so shared records
    (assignedToId, createdById, checklist assignees) remain referable."""
    scrubbed = dict(member)
    for key in (
        "cognitoSub",
        "cognitoUsername",
        "email",
        "phone",
        "preferences",
        "statusNote",
        "whatsappVerified",
        "whatsappLinkedAt",
        "displayName",
    ):
        scrubbed.pop(key, None)
    scrubbed["name"] = ANONYMIZED_MEMBER_NAME
    scrubbed["role"] = "Member"
    scrubbed["scheduleVisibility"] = "private"
    scrubbed["anonymizedAt"] = _now_iso()
    return scrubbed


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _delete_cognito_user(
    config: Any,
    cognito_sub: str,
    cognito_username: Optional[str] = None,
    cognito_client: Any = None,
) -> str:
    """Delete the Cognito user. Returns 'deleted', 'already_deleted' or
    'skipped' (no user pool configured). Raises AccountDeletionError on
    real AWS failures."""
    if not getattr(config, "is_aws_enabled", False) or not getattr(
        config, "cognito_user_pool_id", ""
    ):
        return "skipped"

    if cognito_client is None:
        import boto3  # type: ignore

        cognito_client = boto3.client(
            "cognito-idp", region_name=getattr(config, "aws_region", "ap-south-1")
        )

    pool_id = config.cognito_user_pool_id

    def _delete(username: str) -> bool:
        try:
            cognito_client.admin_delete_user(UserPoolId=pool_id, Username=username)
            return True
        except Exception as exc:  # noqa: BLE001 - normalise AWS errors below
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code == "UserNotFoundException":
                return False
            raise

    try:
        # Preferred path: the Cognito username is the verified email used at
        # sign-up. Fall back to a sub lookup when the JWT has no email.
        if cognito_username:
            if _delete(cognito_username):
                return "deleted"
        else:
            resp = cognito_client.list_users(
                UserPoolId=pool_id, Filter=f'sub = "{cognito_sub}"', Limit=1
            )
            users = resp.get("Users", [])
            if users and _delete(users[0]["Username"]):
                return "deleted"
            if users:
                # admin_delete_user reported UserNotFound for a listed user;
                # treat the account as already gone.
                return "already_deleted"
            # No user found by sub and no username hint: nothing to delete.
            if not cognito_username:
                return "already_deleted"

        # Username hint missed; resolve by sub as a last resort.
        resp = cognito_client.list_users(
            UserPoolId=pool_id, Filter=f'sub = "{cognito_sub}"', Limit=1
        )
        users = resp.get("Users", [])
        if not users:
            return "already_deleted"
        _delete(users[0]["Username"])
        return "deleted"
    except AccountDeletionError:
        raise
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
        if code == "UserNotFoundException":
            return "already_deleted"
        logger.error(
            "Cognito account deletion failed for sub %s...: %s",
            (cognito_sub or "")[:8],
            code or type(exc).__name__,
        )
        raise AccountDeletionError(
            "Your household data was removed, but deleting your sign-in "
            "failed. Please try again — the request is safe to repeat.",
            status_code=502,
            dataDeleted=True,
        ) from exc


def delete_account(
    repo: Any,
    config: Any,
    cognito_sub: str,
    cognito_username: Optional[str] = None,
    cognito_client: Any = None,
) -> Dict[str, Any]:
    """Delete the account identified by ``cognito_sub`` (from the verified
    JWT — never a client-supplied id). Returns a summary dict; raises
    AccountDeletionError on blocks or partial failures."""
    if not cognito_sub:
        raise AccountDeletionError("Authentication required.", status_code=401)

    memberships = repo.get_user_memberships(cognito_sub)
    seen_households = set()
    targets: List[Dict[str, Any]] = []
    for membership in memberships:
        hh_id = membership.get("householdId")
        if not hh_id or hh_id in seen_households:
            continue
        seen_households.add(hh_id)
        member = repo.get_household_member_by_sub(hh_id, cognito_sub)
        if member:
            targets.append({"householdId": hh_id, "member": member})

    # --- Household safety checks (before any mutation) ---
    blocked: List[str] = []
    plans: List[Dict[str, Any]] = []
    for target in targets:
        hh_id = target["householdId"]
        member = target["member"]
        bundle = repo.get_household_bundle(hh_id)
        hh_name = (bundle.get("household") or {}).get("name") or hh_id
        hh_members = bundle.get("members") or []
        admins = [m for m in hh_members if m.get("role") == "Admin"]

        if member.get("role") == "Admin" and len(admins) <= 1:
            blocked.append(
                f"{hh_name}: you are the only administrator. Transfer the "
                "Admin role to another member before deleting your account."
            )
            continue
        if len(hh_members) <= 1:
            blocked.append(
                f"{hh_name}: you are the only member. Add another member or "
                "handle the household before deleting your account."
            )
            continue
        plans.append({**target, "bundle": bundle, "householdName": hh_name})

    if blocked:
        raise AccountDeletionError(
            "Account deletion is blocked: " + " ".join(blocked),
            status_code=409,
        )

    # --- Anonymise memberships & remove personal schedules, memories & conversations ---
    anonymised = 0
    schedules_deleted = 0
    try:
        user_keys_to_scrub = {cognito_sub}
        for plan in plans:
            hh_id = plan["householdId"]
            member = plan["member"]
            if member.get("id"):
                user_keys_to_scrub.add(str(member["id"]))
            scrubbed = _anonymise_member(member)
            repo.put_entity("members", scrubbed, "MEMBER")
            anonymised += 1
            for sched in plan["bundle"].get("personalSchedules", []):
                if sched.get("memberId") == member.get("id"):
                    if repo.delete_entity(
                        "personalSchedules", hh_id, sched["id"], "SCHEDULE"
                    ):
                        schedules_deleted += 1
        for ukey in user_keys_to_scrub:
            if hasattr(repo, "list_user_memories"):
                for mem in repo.list_user_memories(ukey):
                    repo.delete_user_memory(ukey, mem["id"])
            if hasattr(repo, "clear_user_conversations"):
                repo.clear_user_conversations(ukey)
    except Exception as exc:
        logger.error(
            "Account deletion data phase failed for sub %s...: %s",
            cognito_sub[:8],
            type(exc).__name__,
        )
        raise AccountDeletionError(
            "Account deletion could not be completed. No sign-in changes "
            "were made — please try again.",
            status_code=500,
            retryable=True,
        ) from exc

    # --- Delete the Cognito identity last (retry-safe) ---
    cognito_status = _delete_cognito_user(
        config, cognito_sub, cognito_username, cognito_client
    )

    logger.info(
        "Account deletion completed for sub %s...: memberships=%d "
        "schedules=%d cognito=%s",
        cognito_sub[:8],
        anonymised,
        schedules_deleted,
        cognito_status,
    )
    return {
        "deleted": True,
        "membershipsAnonymised": anonymised,
        "personalSchedulesDeleted": schedules_deleted,
        "cognitoUser": cognito_status,
        "households": [p["householdName"] for p in plans],
    }
