"""Phase 2 tests: structured recommendations, generic assignment, rescheduling,
Bedrock spec validation, and proactive suggestion scanning."""

import json
import sys
import types
from datetime import datetime, timedelta

from backend.coordinator import (
    _call_bedrock_if_configured,
    _validate_bedrock_spec,
    coordinate_natural_language,
    scan_household_for_suggestions,
)


def _members():
    return [
        {"id": "mem-mom", "name": "Mom", "role": "Admin", "householdId": "hh-1"},
        {"id": "mem-dad", "name": "Dad", "role": "Parent", "householdId": "hh-1"},
        {"id": "mem-kid", "name": "Aarav", "role": "Child", "householdId": "hh-1"},
    ]


def _avail(member_id, date, start="09:00", end="12:00", sched_id=None, visibility="full"):
    return {
        "id": sched_id or f"s-{member_id}-{date}",
        "householdId": "hh-1",
        "memberId": member_id,
        "title": "Declared availability",
        "category": "Personal",
        "entryType": "available",
        "date": date,
        "startTime": start,
        "endTime": end,
        "isRecurring": False,
        "weekdays": [],
        "startDate": date,
        "visibility": visibility,
    }


def _busy(member_id, date, start, end, sched_id=None, title="Busy block", visibility="full"):
    return {
        "id": sched_id or f"b-{member_id}-{date}-{start}",
        "householdId": "hh-1",
        "memberId": member_id,
        "title": title,
        "category": "Work",
        "entryType": "busy",
        "date": date,
        "startTime": start,
        "endTime": end,
        "isRecurring": False,
        "weekdays": [],
        "startDate": date,
        "visibility": visibility,
    }


def _event(eid, member_id, date, start, end, title="Event", **kw):
    ev = {
        "id": eid,
        "householdId": "hh-1",
        "title": title,
        "memberId": member_id,
        "assignedToId": kw.pop("assignedToId", member_id),
        "date": date,
        "startTime": start,
        "endTime": end,
        "category": "Family",
        "recurrence": "none",
        "reminderMinutes": 15,
        "visibility": "full",
        "status": "Confirmed",
    }
    ev.update(kw)
    return ev


def _state(events=None, schedules=None, tasks=None, suggestions=None):
    return {
        "members": _members(),
        "events": events or [],
        "personalSchedules": schedules or [],
        "tasks": tasks or [],
        "bills": [],
        "suggestions": suggestions or [],
    }


# ---------------- Bedrock spec validation ----------------


def test_bedrock_spec_validation_accepts_and_sanitizes():
    members = _members()
    events = [_event("e1", "mem-mom", "2026-12-21", "10:00", "11:00")]
    spec = _validate_bedrock_spec(
        {
            "intent": "assign_task",
            "taskTitle": "Buy groceries",
            "memberName": "Dad",
            "beneficiaryName": "Mom",
            "date": "2026-12-21",
            "startTime": "17:00",
            "endTime": "18:00",
            "count": 99,
            "explanation": "User wants a grocery runner.",
        },
        members,
        events,
        "2026-12-20",
    )
    assert spec is not None
    assert spec["intent"] == "assign_task"
    assert spec["memberId"] == "mem-dad"
    assert spec["beneficiaryId"] == "mem-mom"
    assert spec["date"] == "2026-12-21"
    assert spec["count"] == 5  # clamped


def test_bedrock_spec_validation_rejects_bad_input():
    members = _members()
    assert _validate_bedrock_spec("not a dict", members, [], "2026-12-20") is None
    assert _validate_bedrock_spec({"intent": "delete_all_data"}, members, [], "2026-12-20") is None
    assert _validate_bedrock_spec({}, members, [], "2026-12-20") is None
    # Unknown member name resolves to None rather than a hallucinated id
    spec = _validate_bedrock_spec(
        {"intent": "assign_task", "memberName": "Zorp McFlutter"},
        members,
        [],
        "2026-12-20",
    )
    assert spec is not None
    assert spec["memberId"] is None
    # Invalid date is dropped
    spec2 = _validate_bedrock_spec(
        {"intent": "assign_task", "date": "21/12/2026", "startTime": "9am"},
        members,
        [],
        "2026-12-20",
    )
    assert spec2 is not None
    assert "date" not in spec2
    assert "startTime" not in spec2


def test_bedrock_structured_call_mocked_and_fallback(monkeypatch):
    members = _members()

    class _FakeClient:
        def __init__(self, payload):
            self.payload = payload

        def converse(self, **kwargs):
            return {
                "output": {
                    "message": {"content": [{"text": self.payload}]}
                }
            }

    class _FakeBoto3:
        def __init__(self, payload):
            self.payload = payload

        def client(self, *a, **k):
            return _FakeClient(self.payload)

    cfg = types.SimpleNamespace(
        is_bedrock_configured=True,
        aws_region="ap-south-1",
        bedrock_model_id="test-model",
    )

    good_json = json.dumps(
        {
            "intent": "assign_task",
            "taskTitle": "Walk the dog",
            "memberName": "Dad",
            "date": "2026-12-21",
            "startTime": "18:00",
        }
    )
    monkeypatch.setitem(sys.modules, "boto3", _FakeBoto3(good_json))
    spec = _call_bedrock_if_configured(
        "Who should walk the dog?", {}, cfg, members, [], "2026-12-20"
    )
    assert spec is not None
    assert spec["intent"] == "assign_task"
    assert spec["memberId"] == "mem-dad"

    # Malformed JSON -> None -> deterministic fallback
    monkeypatch.setitem(sys.modules, "boto3", _FakeBoto3("here is your answer: no json"))
    spec_bad = _call_bedrock_if_configured(
        "Who should walk the dog?", {}, cfg, members, [], "2026-12-20"
    )
    assert spec_bad is None

    # Unsupported intent -> rejected by validation
    monkeypatch.setitem(
        sys.modules, "boto3", _FakeBoto3(json.dumps({"intent": "launch_missiles"}))
    )
    spec_bad2 = _call_bedrock_if_configured(
        "x", {}, cfg, members, [], "2026-12-20"
    )
    assert spec_bad2 is None

    # boto3 raising -> graceful None
    class _BoomBoto3:
        def client(self, *a, **k):
            raise RuntimeError("no credentials")

    monkeypatch.setitem(sys.modules, "boto3", _BoomBoto3())
    assert (
        _call_bedrock_if_configured("x", {}, cfg, members, [], "2026-12-20") is None
    )

    # Disabled config -> None without touching boto3
    cfg_off = types.SimpleNamespace(is_bedrock_configured=False)
    assert (
        _call_bedrock_if_configured("x", {}, cfg_off, members, [], "2026-12-20") is None
    )


def test_coordinate_uses_bedrock_spec_then_deterministic_engine(monkeypatch):
    members = _members()
    schedules = [
        _avail("mem-dad", "2026-12-21", "17:00", "20:00"),
    ]
    state = _state(schedules=schedules)

    class _FakeClient:
        def converse(self, **kwargs):
            return {
                "output": {
                    "message": {
                        "content": [
                            {
                                "text": json.dumps(
                                    {
                                        "intent": "assign_task",
                                        "taskTitle": "Grocery run",
                                        "memberName": "Dad",
                                        "date": "2026-12-21",
                                        "startTime": "18:00",
                                        "endTime": "19:00",
                                    }
                                )
                            }
                        ]
                    }
                }
            }

    class _FakeBoto3:
        def client(self, *a, **k):
            return _FakeClient()

    monkeypatch.setitem(sys.modules, "boto3", _FakeBoto3())
    cfg = types.SimpleNamespace(
        is_bedrock_configured=True,
        aws_region="ap-south-1",
        bedrock_model_id="test-model",
    )
    res = coordinate_natural_language(
        "Please handle the groceries", state, "2026-12-20", cfg
    )
    # Bedrock extracted the spec; the deterministic engine still decided availability
    assert res["engine"] == "amazon-bedrock"
    assert res["intent"] == "coordinate_assignment"
    assert res["recommendedMemberId"] == "mem-dad"
    assert res["proposedAction"]["startTime"] == "18:00"
    assert res["requiresConfirmation"] is True


def test_gemini_provider_mocked_and_context_minimized(monkeypatch):
    import backend.llm_providers as providers

    seen = {}

    class _FakeGemini:
        def extract(self, instruction, context):
            seen["instruction"] = instruction
            seen["context"] = context
            return {"intent": "assign_task", "taskTitle": "Grocery shopping"}

    monkeypatch.setattr(providers, "make_provider", lambda config: _FakeGemini())
    cfg = types.SimpleNamespace(llm_provider="gemini", llm_model="gemini-3.5-flash-lite")
    spec = __import__("backend.coordinator", fromlist=["_call_llm_if_configured"])._call_llm_if_configured(
        "Please arrange grocery shopping", {
            "referenceDate": "2026-12-20",
            "members": [{"id": "secret-id", "name": "Mom", "role": "Admin"}],
            "eventsOnDate": [{"id": "event-id", "title": "School", "date": "2026-12-20", "startTime": "09:00", "endTime": "10:00"}],
            "personalSchedulesSummary": [{"memberId": "secret-id", "title": "Private appointment"}],
        }, cfg, _members(), [], "2026-12-20"
    )
    assert spec and spec["intent"] == "assign_task"
    assert spec["_provider"] == "gemini"
    assert "id" not in seen["context"]["members"][0]
    assert "personalSchedulesSummary" not in seen["context"]
    assert "id" not in seen["context"]["eventsOnDate"][0]


def test_grocery_request_misclassified_as_event_still_uses_assignment_engine(monkeypatch):
    import backend.coordinator as coordinator

    monkeypatch.setattr(coordinator, "_call_llm_if_configured", lambda *args, **kwargs: {
        "intent": "create_event", "taskTitle": "Grocery shopping", "_provider": "gemini"
    })
    state = _state(schedules=[_avail("mem-dad", "2026-12-21", "09:00", "12:00")])
    result = coordinate_natural_language(
        "Please arrange grocery shopping for Monday", state, "2026-12-20",
        types.SimpleNamespace(llm_provider="gemini", llm_model="gemini-3.5-flash-lite"),
    )
    assert result["intent"] == "coordinate_assignment"
    assert result["engine"] == "google-gemini"
    assert result["proposedAction"]["type"] == "assign_responsibility"


# ---------------- Generic assignment ----------------


def test_assignment_day_level_recommends_declared_member():
    state = _state(schedules=[_avail("mem-dad", "2026-12-21")])
    res = coordinate_natural_language(
        "Who should handle grocery shopping tomorrow?", state, "2026-12-20"
    )
    assert res["intent"] == "coordinate_assignment"
    assert res["recommendedMemberId"] == "mem-dad"
    assert res["engine"] == "deterministic-nlp-fallback"
    assert res["recommendations"]
    assert res["recommendations"][0]["memberId"] == "mem-dad"
    assert res["recommendations"][0]["availabilityState"] == "Available"
    assert res["proposedAction"]["type"] == "assign_responsibility"
    assert res["requiresConfirmation"] is True


def test_assignment_unknown_availability_never_assigned():
    state = _state()
    res = coordinate_natural_language(
        "Who should handle grocery shopping tomorrow?", state, "2026-12-20"
    )
    assert res["intent"] == "availability_unknown"
    assert res.get("recommendedMemberId") is None
    assert res.get("proposedAction") is None


def test_assignment_with_time_uses_window_eval():
    state = _state(schedules=[_avail("mem-dad", "2026-12-21", "19:00", "21:00")])
    res = coordinate_natural_language(
        "Who can pick up groceries tomorrow at 7:00 PM?", state, "2026-12-20"
    )
    assert res["intent"] == "coordinate_assignment"
    assert res["recommendedMemberId"] == "mem-dad"
    assert res["proposedAction"]["startTime"] == "19:00"


def test_assignment_beneficiary_detection():
    state = _state(schedules=[_avail("mem-dad", "2026-12-21", "09:00", "12:00")])
    res = coordinate_natural_language(
        "Find someone available to take Mom to her appointment on Monday",
        state,
        "2026-12-20",  # Sunday -> Monday 2026-12-21
    )
    assert res["intent"] == "coordinate_assignment"
    assert res["proposedAction"]["beneficiaryId"] == "mem-mom"
    assert res["proposedAction"]["assignedToId"] == "mem-dad"


def test_workload_ranking_orders_by_load():
    events = [
        _event("e1", "mem-mom", "2026-12-14", "09:00", "10:00"),
        _event("e2", "mem-mom", "2026-12-15", "09:00", "10:00"),
        _event("e3", "mem-mom", "2026-12-16", "09:00", "10:00"),
        _event("e4", "mem-dad", "2026-12-14", "09:00", "10:00"),
    ]
    schedules = [_avail("mem-dad", "2026-12-14", "18:00", "21:00")]
    state = _state(events=events, schedules=schedules)
    res = coordinate_natural_language(
        "Who has the least workload this week?", state, "2026-12-20"
    )
    assert res["intent"] == "coordinate_assignment"
    recs = res["recommendations"]
    assert recs
    assert recs[0]["memberId"] == "mem-dad"
    dad_rec = next(r for r in recs if r["memberId"] == "mem-dad")
    mom_rec = next((r for r in recs if r["memberId"] == "mem-mom"), None)
    if mom_rec:
        assert dad_rec["dayLoadCount"] < mom_rec["dayLoadCount"]


# ---------------- Rescheduling ----------------


def test_reschedule_finds_conflict_free_alternatives():
    events = [
        _event("dentist", "mem-mom", "2026-12-21", "10:00", "11:00", title="Dentist Appointment"),
        _event("school-run", "mem-mom", "2026-12-21", "14:00", "15:00", title="School Run"),
    ]
    state = _state(events=events)
    res = coordinate_natural_language(
        "Find another time for the dentist appointment on Monday",
        state,
        "2026-12-20",
    )
    assert res["intent"] == "reschedule_options"
    assert res["requiresConfirmation"] is True
    recs = res["recommendations"]
    assert recs
    assert all(r["action"]["type"] == "reschedule_event" for r in recs)
    assert all(r["action"]["eventId"] == "dentist" for r in recs)
    # Current slot 10:00-11:00 skipped; 14:00-15:00 conflicts with School Run
    starts = [r["action"]["startTime"] for r in recs]
    assert "10:00" not in starts
    assert "14:00" not in starts
    assert res["proposedAction"]["eventId"] == "dentist"
    # Nothing mutated - pure function, events list untouched
    assert len(state["events"]) == 2


def test_reschedule_marks_unknown_and_prefers_non_overlapping_options():
    event = _event("dentist", "mem-mom", "2026-12-21", "10:00", "11:00", title="Dentist")
    result = coordinate_natural_language(
        "Find another time for the dentist appointment on Monday", _state(events=[event]), "2026-12-20"
    )
    recs = result["recommendations"]
    assert recs
    assert all(r["availabilityState"] == "Unknown" for r in recs)
    assert all("not declared availability" in r["explanation"] for r in recs)
    slots = [(r["action"]["startTime"], r["action"]["endTime"]) for r in recs]
    for i, (start_a, end_a) in enumerate(slots):
        for start_b, end_b in slots[i + 1:]:
            assert not (start_a < end_b and start_b < end_a)
    assert result["reply"].endswith("Nothing has been changed yet.")


def test_reschedule_everyone_free_excludes_unknown_and_reply_is_complete():
    event = _event("dentist", "mem-mom", "2026-12-21", "10:00", "11:00", title="Dentist")
    schedules = [_avail("mem-mom", "2026-12-21", "08:00", "11:00")]
    result = coordinate_natural_language(
        "Find another time for the dentist appointment when everyone is free on Monday",
        _state(events=[event], schedules=schedules), "2026-12-20",
    )
    assert result["recommendations"]
    assert all(r["availabilityState"] == "Available" for r in result["recommendations"])
    assert result["reply"] and "Nothing has been changed yet." in result["reply"]


def test_reschedule_everyone_free_requires_declared_availability():
    events = [
        _event(
            "family-lunch",
            "mem-mom",
            "2026-12-21",
            "12:00",
            "13:00",
            title="Family Lunch",
            assignedToId="mem-dad",
        )
    ]
    # Only Mom declared 08:00-09:00 and Dad declared 19:00-20:00 -> no slot where BOTH free
    schedules = [
        _avail("mem-mom", "2026-12-21", "08:00", "09:00"),
        _avail("mem-dad", "2026-12-21", "19:00", "20:00"),
    ]
    state = _state(events=events, schedules=schedules)
    res = coordinate_natural_language(
        "Move this event to a time when everyone is free",
        state,
        "2026-12-20",
    )
    assert res["intent"] == "reschedule_options"
    # No slot satisfies both declared windows (09:00 slot: mom window ends 09:00,
    # has_declared_availability needs full coverage) -> either empty or all Available
    for r in res["recommendations"]:
        assert r["availabilityState"] == "Available"


def test_reschedule_without_match_asks_for_clarification():
    state = _state()
    res = coordinate_natural_language(
        "Find another time for the dentist appointment",
        state,
        "2026-12-20",
    )
    assert res["intent"] == "reschedule_options"
    assert res["requiresConfirmation"] is False
    assert res["recommendations"] == []


# ---------------- Proactive scan ----------------


def test_scan_generates_and_dedupes_suggestions():
    tomorrow = (datetime.strptime("2026-12-20", "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    members = _members()
    events = [
        _event(
            "evt-driver",
            "mem-mom",
            tomorrow,
            "15:00",
            "15:30",
            title="School Pickup",
            assignedToId=None,
            status="Needs Driver",
        ),
        _event("evt-a", "mem-mom", tomorrow, "09:00", "10:00", title="Event A"),
        _event("evt-b", "mem-mom", tomorrow, "09:30", "10:30", title="Event B"),
    ]
    tasks = [
        {
            "id": "tsk-unassigned",
            "householdId": "hh-1",
            "title": "Book plumber",
            "assignedToId": "",
            "createdById": "mem-mom",
            "dueDate": (datetime.strptime("2026-12-20", "%Y-%m-%d") + timedelta(days=2)).strftime("%Y-%m-%d"),
            "priority": "Medium",
            "category": "Home",
            "status": "Pending",
        },
        {
            "id": "tsk-overdue",
            "householdId": "hh-1",
            "title": "Pay society fees",
            "assignedToId": "mem-dad",
            "createdById": "mem-mom",
            "dueDate": "2026-12-15",
            "priority": "High",
            "category": "Bills",
            "status": "Pending",
        },
    ]
    schedules = [
        _avail("mem-dad", tomorrow, "15:00", "16:00"),
        _avail("mem-dad", "2026-12-22", "09:00", "12:00"),
        _avail("mem-dad", "2026-12-20", "09:00", "12:00"),
    ]

    first = scan_household_for_suggestions(
        members, events, tasks, schedules, [], "2026-12-20", household_id="hh-1"
    )
    kinds = {s["kind"] for s in first}
    assert "event_assignee" in kinds
    assert "task_unassigned" in kinds
    assert "task_overdue" in kinds
    assert "schedule_conflict" in kinds
    for s in first:
        assert s["status"] == "pending"
        assert s["dedupeKey"]
        assert s["reasoning"]

    driver_sug = next(s for s in first if s["kind"] == "event_assignee")
    assert driver_sug["relatedEventId"] == "evt-driver"
    assert driver_sug["recommendedMemberId"] == "mem-dad"

    # Idempotent: feeding results back as existing produces nothing new
    second = scan_household_for_suggestions(
        members, events, tasks, schedules, first, "2026-12-20", household_id="hh-1"
    )
    assert second == []


def test_scan_skips_non_actionable_and_respects_availability():
    tomorrow = "2026-12-21"
    members = _members()
    # Needs-driver event but NOBODY has declared availability -> not actionable
    events = [
        _event("evt-x", "mem-mom", tomorrow, "10:00", "11:00",
               title="Event X", assignedToId=None, status="Needs Driver")
    ]
    out = scan_household_for_suggestions(
        members, events, [], [], [], "2026-12-20", household_id="hh-1"
    )
    assert not any(s["kind"] == "event_assignee" for s in out)

    # Completed tasks and far-future tasks produce nothing
    tasks = [
        {"id": "t1", "householdId": "hh-1", "title": "Done", "assignedToId": "",
         "dueDate": tomorrow, "status": "Completed"},
        {"id": "t2", "householdId": "hh-1", "title": "Far", "assignedToId": "",
         "dueDate": "2027-06-01", "status": "Pending"},
    ]
    out2 = scan_household_for_suggestions(
        members, [], tasks, [], [], "2026-12-20", household_id="hh-1"
    )
    assert out2 == []
