"""Unit tests for GharWise AI Family Coordinator, deterministic conflicts, and server-side RBAC."""

import json
from datetime import datetime

from backend.coordinator import (
    build_household_availability_overview,
    coordinate_natural_language,
    detect_conflicts,
    evaluate_member_availability,
)
from backend.lambda_handler import lambda_handler
from backend.permissions import (
    PermissionError,
    filter_event_for_viewer,
    filter_schedule_for_viewer,
    require_household_member,
    require_permission,
)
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


def test_personal_schedule_availability_states_recurring_and_overnight():
    members = [
        {"id": "mem-a", "name": "Mom", "role": "Admin"},
        {"id": "mem-b", "name": "Dad", "role": "Parent"},
    ]
    schedules = [
        {
            "id": "s1",
            "householdId": "hh-1",
            "memberId": "mem-a",
            "title": "Night Shift",
            "category": "Work",
            "entryType": "busy",
            "date": "2026-12-21",
            "startTime": "22:00",
            "endTime": "06:00",
            "isRecurring": True,
            "weekdays": ["mon"],
            "startDate": "2026-12-21",
            "endDate": "2026-12-28",
        },
        {
            "id": "s2",
            "householdId": "hh-1",
            "memberId": "mem-a",
            "title": "Declared Morning Availability",
            "category": "Personal",
            "entryType": "available",
            "date": "2026-12-22",
            "startTime": "07:00",
            "endTime": "11:00",
            "isRecurring": False,
            "weekdays": [],
            "startDate": "2026-12-22",
        },
    ]

    # Tuesday 02:00-03:00 overlaps Monday's 22:00-06:00 overnight shift -> Mom Busy, Dad Unknown
    early_tue = evaluate_member_availability(
        members, [], "2026-12-22", "02:00", "03:00", personal_schedules=schedules
    )
    by_id_early = {c["member"]["id"]: c for c in early_tue}
    assert by_id_early["mem-a"]["availabilityState"] == "Busy"
    assert by_id_early["mem-b"]["availabilityState"] == "Unknown"
    assert by_id_early["mem-b"]["available"] is False

    # Tuesday 08:00-09:00 -> Mom explicitly Available, Dad still Unknown
    morning_tue = evaluate_member_availability(
        members, [], "2026-12-22", "08:00", "09:00", personal_schedules=schedules
    )
    by_id_morning = {c["member"]["id"]: c for c in morning_tue}
    assert by_id_morning["mem-a"]["availabilityState"] == "Available"
    assert by_id_morning["mem-b"]["availabilityState"] == "Unknown"

    # Coordinator must refuse assignment when everyone is Busy or Unknown
    state_unknown = {"members": members, "events": [], "personalSchedules": [schedules[0]], "bills": []}
    res_unknown = coordinate_natural_language(
        "Who can do pickup at 8:00 AM?",
        state_unknown,
        "2026-12-22",
    )
    assert res_unknown["intent"] == "availability_unknown"
    assert res_unknown.get("proposedAction") is None

    # Coordinator recommends Mom when Mom has declared availability and no conflict
    state_avail = {"members": members, "events": [], "personalSchedules": schedules, "bills": []}
    res_avail = coordinate_natural_language(
        "Who can do pickup at 8:00 AM?",
        state_avail,
        "2026-12-22",
    )
    assert res_avail["intent"] == "coordinate_assignment"
    assert res_avail["recommendedMemberId"] == "mem-a"


def test_demo_mode_personal_schedule_routes_and_visibility():
    created = lambda_handler(
        {
            "httpMethod": "POST",
            "path": "/api/schedules",
            "headers": {"X-Demo-User-Id": "mem-aarav", "X-Household-Id": "hh-sharma"},
            "body": json.dumps(
                {
                    "title": "College Lab",
                    "category": "College",
                    "entryType": "busy",
                    "date": "2026-12-22",
                    "startTime": "10:00",
                    "endTime": "12:00",
                    "isRecurring": False,
                    "visibility": "busy_only",
                }
            ),
        },
        None,
    )
    assert created["statusCode"] == 201
    sched = json.loads(created["body"])["schedule"]
    assert sched["memberId"] == "mem-aarav"

    # Visibility redaction helper hides title from non-owners when busy_only
    filtered = filter_schedule_for_viewer(
        sched,
        {"id": "mem-rohan", "role": "Parent"},
        {"mem-aarav": {"id": "mem-aarav", "name": "Aarav"}},
    )
    assert filtered is not None
    assert filtered["isRedacted"] is True
    assert "College Lab" not in filtered["title"]

    # Another demo user cannot delete Aarav's schedule
    forbidden_del = lambda_handler(
        {
            "httpMethod": "DELETE",
            "path": f"/api/schedules/{sched['id']}",
            "headers": {"X-Demo-User-Id": "mem-rohan", "X-Household-Id": "hh-sharma"},
        },
        None,
    )
    assert forbidden_del["statusCode"] == 403

    # Aarav can delete his own schedule cleanly
    ok_del = lambda_handler(
        {
            "httpMethod": "DELETE",
            "path": f"/api/schedules/{sched['id']}",
            "headers": {"X-Demo-User-Id": "mem-aarav", "X-Household-Id": "hh-sharma"},
        },
        None,
    )
    assert ok_del["statusCode"] == 200


def test_household_availability_overview_separates_windows_and_flags_conflicts():
    members = [
        {"id": "mem-mom", "name": "Mom", "displayName": "Mom", "role": "Admin"},
        {"id": "mem-dad", "name": "Dad", "displayName": "Dad", "role": "Parent"},
        {"id": "mem-kid", "name": "Aarav", "displayName": "Aarav", "role": "Child"},
    ]
    schedules = [
        {
            "id": "avail-mom",
            "householdId": "hh-1",
            "memberId": "mem-mom",
            "title": "Evening Free Window",
            "category": "Personal",
            "entryType": "available",
            "date": "2026-12-21",
            "startTime": "17:00",
            "endTime": "21:00",
            "isRecurring": True,
            "weekdays": ["mon", "wed", "fri"],
            "startDate": "2026-12-21",
            "endDate": None,
            "visibility": "full",
        },
        {
            "id": "busy-mom",
            "householdId": "hh-1",
            "memberId": "mem-mom",
            "title": "Dental Appointment",
            "category": "Other",
            "entryType": "busy",
            "date": "2026-12-21",
            "startTime": "18:00",
            "endTime": "19:00",
            "isRecurring": False,
            "weekdays": [],
            "startDate": "2026-12-21",
            "visibility": "full",
        },
        {
            "id": "avail-dad-parents",
            "householdId": "hh-1",
            "memberId": "mem-dad",
            "title": "Parent-only Free Window",
            "category": "Personal",
            "entryType": "available",
            "date": "2026-12-21",
            "startTime": "19:00",
            "endTime": "21:00",
            "isRecurring": False,
            "weekdays": [],
            "startDate": "2026-12-21",
            "visibility": "parents_only",
        },
    ]

    # Filter schedules as Child viewer -> parents_only hidden from Child
    members_by_id = {m["id"]: m for m in members}
    visible_for_kid = [
        s
        for s in (
            filter_schedule_for_viewer(sc, members_by_id["mem-kid"], members_by_id)
            for sc in schedules
        )
        if s is not None
    ]

    # Query 19:30-20:30 on Mon 2026-12-21 (Mom Available, Dad hidden from kid -> Unknown, Aarav -> Unknown)
    ov_kid = build_household_availability_overview(
        members, [], visible_for_kid, "2026-12-21", "19:30", "20:30"
    )
    by_id_kid = {m["memberId"]: m for m in ov_kid["members"]}
    assert by_id_kid["mem-mom"]["status"] == "Available"
    assert by_id_kid["mem-mom"]["availableWindows"][0]["hasConflict"] is True
    assert by_id_kid["mem-mom"]["busyCommitments"][0]["title"] == "Dental Appointment"
    assert by_id_kid["mem-dad"]["status"] == "Unknown"
    assert by_id_kid["mem-kid"]["status"] == "Unknown"

    # Query Demo Lambda GET /api/availability for 2026-12-21 17:15-17:45
    demo_resp = lambda_handler(
        {
            "httpMethod": "GET",
            "path": "/api/availability",
            "headers": {"X-Demo-User-Id": "mem-rohan", "X-Household-Id": "hh-sharma"},
            "queryStringParameters": {
                "date": "2026-12-21",
                "startTime": "17:15",
                "endTime": "17:45",
            },
        },
        None,
    )
    assert demo_resp["statusCode"] == 200
    demo_ov = json.loads(demo_resp["body"])
    dad_demo = next(m for m in demo_ov["members"] if m["memberId"] == "mem-rohan")
    assert dad_demo["status"] == "Available"
    assert len(dad_demo["availableWindows"]) >= 1


def test_demo_mode_grocery_crud_and_household_isolation():
    created = lambda_handler(
        {
            "httpMethod": "POST",
            "path": "/api/groceries",
            "headers": {"X-Demo-User-Id": "mem-rohan", "X-Household-Id": "hh-sharma"},
            "body": json.dumps(
                {
                    "name": "Cardamom Pods",
                    "quantity": "100",
                    "unit": "g",
                    "category": "Pantry",
                    "priority": "High",
                    "assignedToId": "mem-adwaitha",
                    "notes": "Green whole pods",
                    "mergeDuplicates": False,
                }
            ),
        },
        None,
    )
    assert created["statusCode"] == 201
    grocery = json.loads(created["body"])["grocery"]
    assert grocery["unit"] == "g"
    assert grocery["priority"] == "High"
    assert grocery["assignedToId"] == "mem-adwaitha"

    # Retrieve with filters
    fetched = lambda_handler(
        {
            "httpMethod": "GET",
            "path": "/api/groceries",
            "headers": {"X-Demo-User-Id": "mem-adwaitha", "X-Household-Id": "hh-sharma"},
            "queryStringParameters": {"category": "Pantry", "purchased": "false"},
        },
        None,
    )
    assert fetched["statusCode"] == 200
    assert any(g["id"] == grocery["id"] for g in json.loads(fetched["body"])["groceries"])

    # Toggle purchased & update notes
    patched = lambda_handler(
        {
            "httpMethod": "PATCH",
            "path": f"/api/groceries/{grocery['id']}",
            "headers": {"X-Demo-User-Id": "mem-adwaitha", "X-Household-Id": "hh-sharma"},
            "body": json.dumps({"purchased": True, "notes": "Bought fresh pack"}),
        },
        None,
    )
    assert patched["statusCode"] == 200
    assert json.loads(patched["body"])["grocery"]["purchased"] is True

    # Cross-household user rejected
    denied = lambda_handler(
        {
            "httpMethod": "DELETE",
            "path": f"/api/groceries/{grocery['id']}",
            "headers": {"X-Demo-User-Id": "mem-patel-meera", "X-Household-Id": "hh-sharma"},
        },
        None,
    )
    assert denied["statusCode"] == 403

    # Clean up demo grocery
    deleted = lambda_handler(
        {
            "httpMethod": "DELETE",
            "path": f"/api/groceries/{grocery['id']}",
            "headers": {"X-Demo-User-Id": "mem-rohan", "X-Household-Id": "hh-sharma"},
        },
        None,
    )
    assert deleted["statusCode"] == 200


def test_demo_mode_bill_extract_and_monthly_breakdown():
    resp = lambda_handler(
        {
            "httpMethod": "POST",
            "path": "/api/bills/extract",
            "headers": {"X-Demo-User-Id": "mem-adwaitha", "X-Household-Id": "hh-sharma"},
            "body": json.dumps(
                {
                    "filename": "tata-power-dec.pdf",
                    "rawText": "Tata Power Bill Amount ₹2890 Due 2026-12-28",
                }
            ),
        },
        None,
    )
    assert resp["statusCode"] == 200
    data = json.loads(resp["body"])
    assert data["billType"] == "Electricity"
    assert data["amount"] == 2890.0
    assert data["dueDate"] == "2026-12-28"

    list_resp = lambda_handler(
        {
            "httpMethod": "GET",
            "path": "/api/bills",
            "headers": {"X-Demo-User-Id": "mem-adwaitha", "X-Household-Id": "hh-sharma"},
        },
        None,
    )
    assert list_resp["statusCode"] == 200
    listed = json.loads(list_resp["body"])
    assert len(listed["bills"]) >= 1
    assert listed["breakdown"]["upcomingTotal"] >= 0
