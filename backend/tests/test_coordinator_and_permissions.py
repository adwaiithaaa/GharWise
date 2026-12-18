"""Unit tests for GharWise AI Family Coordinator, deterministic conflicts, and server-side RBAC."""

import json
from datetime import datetime

from backend.coordinator import coordinate_natural_language, detect_conflicts
from backend.lambda_handler import lambda_handler
from backend.permissions import PermissionError, filter_event_for_viewer, require_household_member, require_permission
from backend.repository import build_seed_data


def test_swimming_pickup_suggestion_respects_mom_conflict_and_dad_free():
    seed = build_seed_data()
    today = datetime.now().strftime("%Y-%m-%d")
    state = {
        "members": [m for m in seed["members"] if m["householdId"] == "hh-sharma"],
        "events": [e for e in seed["events"] if e["householdId"] == "hh-sharma"],
        "bills": [b for b in seed["bills"] if b["householdId"] == "hh-sharma"],
    }
    res = coordinate_natural_language(
        "Mom has work until 8 PM. Aarav has swimming at 5:30 PM. Dad is free after 5.",
        state,
        today,
    )
    assert res["requiresConfirmation"] is True
    assert res["recommendedMemberName"] == "Dad"
    assert "Dad" in res["confirmationPrompt"]
    assert "Aarav" in res["confirmationPrompt"]


def test_conflict_detection_uses_travel_buffer():
    events = [
        {
            "id": "e1",
            "memberId": "mem-rohan",
            "date": "2026-12-17",
            "startTime": "17:00",
            "endTime": "17:40",
            "title": "Office Call",
        }
    ]
    # 17:45 overlaps when 15m travel buffer is applied
    conflicts = detect_conflicts(events, "mem-rohan", "2026-12-17", "17:45", "18:30", travel_buffer_mins=15)
    assert len(conflicts) == 1


def test_household_isolation_and_child_rbac():
    seed = build_seed_data()
    sharma_members = [m for m in seed["members"] if m["householdId"] == "hh-sharma"]

    # Cross-household access must be rejected
    try:
        require_household_member(sharma_members, "mem-patel-meera", "hh-sharma")
        assert False, "Expected PermissionError"
    except PermissionError as err:
        assert err.status_code == 403

    # Child cannot manage bills
    aarav = next(m for m in sharma_members if m["id"] == "mem-aarav")
    try:
        require_permission(aarav, "manage_bills")
        assert False, "Expected PermissionError"
    except PermissionError as err:
        assert err.status_code == 403


def test_schedule_visibility_redacts_busy_only():
    members_by_id = {
        "mem-adwaitha": {"id": "mem-adwaitha", "name": "Mom", "role": "Admin", "scheduleVisibility": "busy_only"},
        "mem-aarav": {"id": "mem-aarav", "name": "Aarav", "role": "Child", "scheduleVisibility": "full"},
    }
    ev = {"id": "e1", "memberId": "mem-adwaitha", "title": "Confidential HR Sync", "location": "Room 4", "visibility": "busy_only"}
    filtered = filter_event_for_viewer(ev, members_by_id["mem-aarav"], members_by_id)
    assert filtered is not None
    assert filtered["isRedacted"] is True
    assert "Confidential" not in filtered["title"]


def test_lambda_health_and_workspace_isolation():
    resp = lambda_handler({"httpMethod": "GET", "path": "/api/health"}, None)
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["service"] == "GharWise API"

    # Patel member requesting Sharma workspace must receive 403
    denied = lambda_handler(
        {
            "httpMethod": "GET",
            "path": "/api/workspace",
            "headers": {"X-Demo-User-Id": "mem-patel-meera", "X-Household-Id": "hh-sharma"},
        },
        None,
    )
    assert denied["statusCode"] == 403
