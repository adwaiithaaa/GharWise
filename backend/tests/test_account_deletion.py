"""Tests for secure self-service account deletion (DELETE /api/account)."""

import json
from typing import Any, Dict, List

import pytest

from backend import lambda_handler as lh
from backend.account_deletion import AccountDeletionError, delete_account
from backend.config import AppConfig
from backend.repository import HouseholdRepository
from test_lambda_aws_mode import (
    FakeDynamoResource,
    FakeDynamoTable,
    _aws_config,
    _jwt_event,
    _with_aws_lambda,
)


def _member(member_id: str, hh: str, sub: str, name: str, role: str) -> Dict[str, Any]:
    return {
        "id": member_id,
        "householdId": hh,
        "cognitoSub": sub,
        "name": name,
        "email": f"{name.lower()}@test.dev",
        "role": role,
        "phone": "+91-90000-00000",
        "preferences": {"dateFormat": "DD/MM/YYYY"},
        "scheduleVisibility": "full",
    }


def _seed_two_admin_household(repo: HouseholdRepository, table: FakeDynamoTable):
    """Household with two admins (sub-a, sub-b) plus a plain member."""
    hh = {
        "id": "hh-del",
        "name": "Deletion Test Home",
        "inviteCode": "DEL-1234",
        "createdAt": "2026-01-01T00:00:00Z",
        "timezone": "Asia/Kolkata",
        "currency": "INR",
    }
    repo.put_entity("households", hh, "META")
    for m in [
        _member("mem-a", "hh-del", "sub-a", "Alice", "Admin"),
        _member("mem-b", "hh-del", "sub-b", "Bob", "Admin"),
        _member("mem-c", "hh-del", "sub-c", "Cara", "Member"),
    ]:
        repo.put_entity("members", m, "MEMBER")
    # Shared data that must survive deletion
    repo.put_entity(
        "events",
        {
            "id": "evt-1",
            "householdId": "hh-del",
            "title": "Family Dinner",
            "memberId": "mem-a",
            "assignedToId": "mem-c",
            "date": "2026-12-25",
            "startTime": "19:00",
            "endTime": "20:00",
            "category": "Family",
            "recurrence": "none",
            "reminderMinutes": 15,
            "visibility": "full",
            "status": "Confirmed",
        },
        "EVENT",
    )
    repo.put_entity(
        "tasks",
        {
            "id": "tsk-1",
            "householdId": "hh-del",
            "title": "Pay bills",
            "assignedToId": "mem-c",
            "createdById": "mem-a",
            "dueDate": "2026-12-26",
            "priority": "High",
            "category": "Bills",
            "status": "Pending",
            "accepted": True,
        },
        "TASK",
    )
    repo.put_entity(
        "personalSchedules",
        {
            "id": "sch-a",
            "householdId": "hh-del",
            "memberId": "mem-a",
            "title": "Private gym",
            "category": "Personal",
            "entryType": "busy",
            "date": "2026-12-21",
            "startTime": "07:00",
            "endTime": "08:00",
            "isRecurring": False,
            "weekdays": [],
            "startDate": "2026-12-21",
            "visibility": "private",
        },
        "SCHEDULE",
    )
    return hh


class FakeCognitoClient:
    def __init__(self, fail: bool = False):
        self.deleted: List[str] = []
        self.fail = fail
        self.users = {
            "alice@test.dev": {"Username": "alice@test.dev", "Attributes": [{"Name": "sub", "Value": "sub-a"}]},
            "bob@test.dev": {"Username": "bob@test.dev", "Attributes": [{"Name": "sub", "Value": "sub-b"}]},
            "cara@test.dev": {"Username": "cara@test.dev", "Attributes": [{"Name": "sub", "Value": "sub-c"}]},
        }

    def admin_delete_user(self, UserPoolId: str, Username: str):
        if self.fail:
            raise RuntimeError("CognitoServiceException")
        if Username not in self.users:
            class Err(Exception):
                response = {"Error": {"Code": "UserNotFoundException"}}
            raise Err()
        self.deleted.append(Username)
        del self.users[Username]
        return {}

    def list_users(self, UserPoolId: str, Filter: str = "", Limit: int = 1):
        # Very small sub-filter parser for tests: sub = "sub-x"
        sub = ""
        if 'sub = "' in Filter:
            sub = Filter.split('sub = "', 1)[1].split('"', 1)[0]
        for u in self.users.values():
            attrs = {a["Name"]: a["Value"] for a in u.get("Attributes", [])}
            if attrs.get("sub") == sub:
                return {"Users": [u]}
        return {"Users": []}


def _aws_cfg_with_pool() -> AppConfig:
    cfg = _aws_config()
    return AppConfig(
        **{**cfg.__dict__, "cognito_user_pool_id": "ap-south-1_testpool"}
    )


def test_delete_account_success_preserves_shared_data():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)
    cognito = FakeCognitoClient()

    result = delete_account(repo, cfg, "sub-a", "alice@test.dev", cognito)

    assert result["deleted"] is True
    assert result["membershipsAnonymised"] == 1
    assert result["cognitoUser"] == "deleted"
    assert cognito.deleted == ["alice@test.dev"]

    # Member anonymised: PII gone, cognitoSub gone, id retained
    member = repo.get_entity("members", "hh-del", "mem-a", "MEMBER")
    assert member is not None
    assert member["name"] == "Deleted Member"
    assert member["role"] == "Member"
    assert "cognitoSub" not in member
    assert "email" not in member and "phone" not in member
    assert "preferences" not in member

    # Membership GSI linkage removed
    assert repo.get_user_memberships("sub-a") == []

    # Personal schedule deleted, shared data preserved
    assert repo.get_entity("personalSchedules", "hh-del", "sch-a", "SCHEDULE") is None
    assert repo.get_entity("events", "hh-del", "evt-1", "EVENT") is not None
    assert repo.get_entity("tasks", "hh-del", "tsk-1", "TASK") is not None
    bundle = repo.get_household_bundle("hh-del")
    assert bundle["household"]["name"] == "Deletion Test Home"
    assert len(bundle["members"]) == 3  # anonymised record retained


def test_delete_account_ordinary_member():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)
    cognito = FakeCognitoClient()

    result = delete_account(repo, cfg, "sub-c", "cara@test.dev", cognito)
    assert result["deleted"] is True
    member = repo.get_entity("members", "hh-del", "mem-c", "MEMBER")
    assert member["name"] == "Deleted Member"
    # Other members untouched
    assert repo.get_entity("members", "hh-del", "mem-a", "MEMBER")["name"] == "Alice"


def test_delete_account_sole_admin_blocked():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)
    # Demote Bob so Alice is sole admin
    bob = repo.get_entity("members", "hh-del", "mem-b", "MEMBER")
    repo.put_entity("members", {**bob, "role": "Parent"}, "MEMBER")
    cognito = FakeCognitoClient()

    with pytest.raises(AccountDeletionError) as exc:
        delete_account(repo, cfg, "sub-a", "alice@test.dev", cognito)
    assert exc.value.status_code == 409
    assert "only administrator" in exc.value.message
    # Nothing mutated, Cognito untouched
    assert repo.get_entity("members", "hh-del", "mem-a", "MEMBER")["name"] == "Alice"
    assert cognito.deleted == []


def test_delete_account_idempotent_repeat():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)
    cognito = FakeCognitoClient()

    first = delete_account(repo, cfg, "sub-a", "alice@test.dev", cognito)
    assert first["deleted"] is True
    # Second call: no memberships remain; Cognito user already gone -> safe success
    second = delete_account(repo, cfg, "sub-a", "alice@test.dev", cognito)
    assert second["deleted"] is True
    assert second["membershipsAnonymised"] == 0
    assert second["cognitoUser"] == "already_deleted"


def test_delete_account_cognito_failure_is_partial_and_retryable():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)

    failing = FakeCognitoClient(fail=True)
    with pytest.raises(AccountDeletionError) as exc:
        delete_account(repo, cfg, "sub-a", "alice@test.dev", failing)
    assert exc.value.status_code == 502
    assert exc.value.extra.get("dataDeleted") is True
    # DynamoDB side already anonymised
    assert repo.get_user_memberships("sub-a") == []

    # Retry with healthy Cognito converges
    healthy = FakeCognitoClient()
    retry = delete_account(repo, cfg, "sub-a", "alice@test.dev", healthy)
    assert retry["deleted"] is True
    assert retry["cognitoUser"] == "deleted"


def test_delete_account_cognito_failure_without_email_uses_sub_lookup():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)
    cognito = FakeCognitoClient()

    result = delete_account(repo, cfg, "sub-b", None, cognito)
    assert result["cognitoUser"] == "deleted"
    assert cognito.deleted == ["bob@test.dev"]


def test_delete_account_never_targets_other_users():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)
    cognito = FakeCognitoClient()

    # sub-c deletes own account; sub-a's Cognito user and member record remain
    delete_account(repo, cfg, "sub-c", "cara@test.dev", cognito)
    assert "alice@test.dev" in cognito.users
    assert "bob@test.dev" in cognito.users
    assert repo.get_entity("members", "hh-del", "mem-a", "MEMBER")["name"] == "Alice"


def test_delete_account_lambda_endpoint(monkeypatch):
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    cognito = FakeCognitoClient()

    import boto3

    monkeypatch.setattr(boto3, "client", lambda *a, **k: cognito)
    try:
        _seed_two_admin_household(repo, table)

        # Unauthenticated: no JWT sub -> 401
        no_auth = lh.lambda_handler(_jwt_event("DELETE", "/api/account"))
        assert no_auth["statusCode"] == 401

        # Ordinary member deletion via HTTP
        resp = lh.lambda_handler(
            _jwt_event("DELETE", "/api/account", sub="sub-c", email="cara@test.dev")
        )
        assert resp["statusCode"] == 200
        body = json.loads(resp["body"])
        assert body["deleted"] is True
        assert body["membershipsAnonymised"] == 1
        assert cognito.deleted == ["cara@test.dev"]

        # Repeat request is safe
        again = lh.lambda_handler(
            _jwt_event("DELETE", "/api/account", sub="sub-c", email="cara@test.dev")
        )
        assert again["statusCode"] == 200
        assert json.loads(again["body"])["cognitoUser"] == "already_deleted"
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_delete_account_lambda_sole_admin_409():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        _seed_two_admin_household(repo, table)
        bob = repo.get_entity("members", "hh-del", "mem-b", "MEMBER")
        repo.put_entity("members", {**bob, "role": "Parent"}, "MEMBER")

        resp = lh.lambda_handler(
            _jwt_event("DELETE", "/api/account", sub="sub-a", email="alice@test.dev")
        )
        assert resp["statusCode"] == 409
        body = json.loads(resp["body"])
        assert "only administrator" in body["error"]
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_delete_account_dynamodb_failure_returns_500_retryable():
    table = FakeDynamoTable()
    cfg = _aws_cfg_with_pool()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    _seed_two_admin_household(repo, table)

    class BrokenRepo:
        def get_user_memberships(self, sub):
            return [{"householdId": "hh-del"}]

        def get_household_member_by_sub(self, hh, sub):
            return repo.get_household_member_by_sub(hh, sub)

        def get_household_bundle(self, hh):
            return repo.get_household_bundle(hh)

        def put_entity(self, *a, **k):
            raise RuntimeError("DynamoDB throttled")

        def delete_entity(self, *a, **k):
            return True

    with pytest.raises(AccountDeletionError) as exc:
        delete_account(BrokenRepo(), cfg, "sub-a", "alice@test.dev", FakeCognitoClient())
    assert exc.value.status_code == 500
    assert exc.value.extra.get("retryable") is True
