"""AI Family Coordinator & Tara 4.0 Household Intelligence Engine."""

import json
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .tara_context import build_bounded_llm_payload, detect_prompt_injection, sanitize_untrusted_text, _member_preferred_nickname
from .tara_engine import (
    compute_fairness_penalties,
    extend_proactive_suggestions,
    handle_daily_focus_turn,
    handle_memory_turn,
    handle_workload_comparison_turn,
    resolve_conversational_followup,
    validate_tara_spec,
)

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SCHEDULE_CATEGORIES = ("College", "Work", "Classes", "Personal", "Other")
SCHEDULE_ENTRY_TYPES = ("busy", "available")
SCHEDULE_VISIBILITIES = ("full", "busy_only", "parents_only", "private")
GROCERY_CATEGORIES = ("Dairy", "Produce", "Pantry", "Festive", "Household", "Bakery", "Beverages", "Other")
GROCERY_PRIORITIES = ("High", "Medium", "Low")


def _is_valid_hhmm(val: str) -> bool:
    if not isinstance(val, str) or not re.match(r"^\d{2}:\d{2}$", val.strip()):
        return False
    h, m = map(int, val.strip().split(":"))
    return 0 <= h <= 23 and 0 <= m <= 59


def _is_valid_iso_date(val: str) -> bool:
    if not isinstance(val, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", val.strip()):
        return False
    try:
        datetime.strptime(val.strip(), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_schedule_payload(
    payload: Dict[str, Any], existing: Optional[Dict[str, Any]] = None
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and normalize a personal schedule create/update payload."""
    merged = dict(existing or {})
    for key in (
        "title",
        "category",
        "entryType",
        "date",
        "startTime",
        "endTime",
        "isRecurring",
        "weekdays",
        "startDate",
        "endDate",
        "visibility",
        "notes",
    ):
        if key in payload:
            merged[key] = payload[key]

    title = str(merged.get("title") or "").strip()
    if not title:
        return None, "Schedule title is required."
    if len(title) > 140:
        return None, "Schedule title must be 140 characters or fewer."

    category = str(merged.get("category") or "").strip()
    if category not in SCHEDULE_CATEGORIES:
        return None, f"Invalid category. Must be one of: {', '.join(SCHEDULE_CATEGORIES)}."

    entry_type = str(merged.get("entryType") or "busy").strip().lower()
    if entry_type not in SCHEDULE_ENTRY_TYPES:
        return None, "Invalid entryType. Must be 'busy' or 'available'."

    start_time = str(merged.get("startTime") or "").strip()
    end_time = str(merged.get("endTime") or "").strip()
    if not _is_valid_hhmm(start_time) or not _is_valid_hhmm(end_time):
        return None, "startTime and endTime must be valid HH:MM (24-hour) times."
    if start_time == end_time:
        return None, "startTime and endTime cannot be identical."

    visibility = str(merged.get("visibility") or "full").strip()
    if visibility not in SCHEDULE_VISIBILITIES:
        return None, "Invalid visibility preference."

    is_recurring = bool(merged.get("isRecurring", False))
    notes = str(merged.get("notes") or "").strip()[:400]

    if is_recurring:
        start_date = str(merged.get("startDate") or merged.get("date") or "").strip()
        if not _is_valid_iso_date(start_date):
            return None, "Recurring schedules require a valid startDate (YYYY-MM-DD)."
        raw_end = merged.get("endDate")
        end_date = str(raw_end).strip() if raw_end else None
        if end_date:
            if not _is_valid_iso_date(end_date):
                return None, "endDate must be a valid YYYY-MM-DD date."
            if end_date < start_date:
                return None, "endDate cannot be earlier than startDate."
        raw_days = merged.get("weekdays") or []
        if not isinstance(raw_days, list):
            return None, "weekdays must be a list of weekday codes."
        cleaned_days: List[str] = []
        for d in raw_days:
            code = str(d).strip().lower()
            if code not in WEEKDAYS:
                return None, f"Invalid weekday '{d}'. Expected one of: {', '.join(WEEKDAYS)}."
            if code not in cleaned_days:
                cleaned_days.append(code)
        if not cleaned_days:
            return None, "Recurring schedules require at least one selected weekday."
        anchor_date = start_date
    else:
        anchor_date = str(merged.get("date") or merged.get("startDate") or "").strip()
        if not _is_valid_iso_date(anchor_date):
            return None, "A valid date (YYYY-MM-DD) is required."
        start_date = anchor_date
        end_date = None
        cleaned_days = []

    normalized = {
        "title": title,
        "category": category,
        "entryType": entry_type,
        "date": anchor_date,
        "startTime": start_time,
        "endTime": end_time,
        "isRecurring": is_recurring,
        "weekdays": cleaned_days,
        "startDate": start_date,
        "endDate": end_date,
        "visibility": visibility,
    }
    if notes:
        normalized["notes"] = notes
    return normalized, None


def validate_grocery_payload(
    payload: Dict[str, Any],
    household_members: List[Dict[str, Any]],
    existing: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and normalize a shared household grocery create/update payload."""
    merged = dict(existing or {})
    for key in (
        "name",
        "quantity",
        "unit",
        "category",
        "priority",
        "purchased",
        "assignedToId",
        "notes",
        "recurring",
    ):
        if key in payload:
            merged[key] = payload[key]

    name = str(merged.get("name") or "").strip()
    if not name:
        return None, "Grocery item name is required."
    if len(name) > 140:
        return None, "Grocery item name must be 140 characters or fewer."

    raw_qty = merged.get("quantity")
    quantity = str(raw_qty).strip() if raw_qty is not None else "1"
    if not quantity:
        quantity = "1"
    if len(quantity) > 40:
        return None, "Quantity must be 40 characters or fewer."

    unit = str(merged.get("unit") or "").strip()[:30]

    category = str(merged.get("category") or "Pantry").strip()
    if category not in GROCERY_CATEGORIES:
        return None, f"Invalid category. Must be one of: {', '.join(GROCERY_CATEGORIES)}."

    priority = str(merged.get("priority") or "Medium").strip()
    if priority not in GROCERY_PRIORITIES:
        return None, f"Invalid priority. Must be one of: {', '.join(GROCERY_PRIORITIES)}."

    raw_assigned = merged.get("assignedToId")
    assigned_to_id: Optional[str] = str(raw_assigned).strip() if raw_assigned else None
    if assigned_to_id:
        member_ids = {m.get("id") for m in household_members}
        if assigned_to_id not in member_ids:
            return None, "Assigned member does not belong to this household."

    purchased = bool(merged.get("purchased", False))
    recurring = bool(merged.get("recurring", False))
    notes = str(merged.get("notes") or "").strip()[:400]

    normalized: Dict[str, Any] = {
        "name": name,
        "quantity": quantity,
        "unit": unit,
        "category": category,
        "priority": priority,
        "purchased": purchased,
        "assignedToId": assigned_to_id,
        "recurring": recurring,
        "notes": notes,
    }
    return normalized, None


EVENT_CATEGORIES = ("Work", "Class", "Family", "Appointment", "Festival", "Errand")
EVENT_RECURRENCES = ("none", "daily", "weekdays", "weekly", "monthly")
EVENT_STATUSES = ("Confirmed", "Needs Driver", "Scheduled", "Planning")
TASK_PRIORITIES = ("High", "Medium", "Low")
TASK_STATUSES = ("Pending", "Completed")

_EVENT_PATCH_KEYS = (
    "title",
    "memberId",
    "assignedToId",
    "date",
    "startTime",
    "endTime",
    "category",
    "location",
    "recurrence",
    "reminderMinutes",
    "visibility",
    "status",
    "notes",
)

_TASK_PATCH_KEYS = (
    "title",
    "assignedToId",
    "dueDate",
    "priority",
    "category",
    "status",
    "accepted",
    "notes",
)


def _validate_member_ref(value: Any, member_ids: set, field: str) -> Optional[str]:
    if value is None or value == "":
        return None
    ref = str(value).strip()
    if ref not in member_ids:
        return f"{field} does not belong to this household."
    return None


def validate_event_update_payload(
    existing: Dict[str, Any],
    payload: Dict[str, Any],
    household_members: List[Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and merge a partial calendar-event update. Returns the full merged event."""
    merged = dict(existing)
    for key in _EVENT_PATCH_KEYS:
        if key in payload:
            merged[key] = payload[key]

    member_ids = {m.get("id") for m in household_members}

    title = str(merged.get("title") or "").strip()
    if not title:
        return None, "Event title is required."
    if len(title) > 140:
        return None, "Event title must be 140 characters or fewer."

    date_str = str(merged.get("date") or "").strip()
    if not _is_valid_iso_date(date_str):
        return None, "date must be a valid YYYY-MM-DD date."

    start_time = str(merged.get("startTime") or "").strip()
    end_time = str(merged.get("endTime") or "").strip()
    if not _is_valid_hhmm(start_time) or not _is_valid_hhmm(end_time):
        return None, "startTime and endTime must be valid HH:MM (24-hour) times."
    if start_time == end_time:
        return None, "startTime and endTime cannot be identical."

    if "category" in payload:
        category = str(merged.get("category") or "").strip()
        if category not in EVENT_CATEGORIES:
            return None, f"Invalid category. Must be one of: {', '.join(EVENT_CATEGORIES)}."

    if "recurrence" in payload:
        recurrence = str(merged.get("recurrence") or "none").strip()
        if recurrence not in EVENT_RECURRENCES:
            return None, f"Invalid recurrence. Must be one of: {', '.join(EVENT_RECURRENCES)}."

    if "status" in payload:
        status = str(merged.get("status") or "").strip()
        if status not in EVENT_STATUSES:
            return None, f"Invalid status. Must be one of: {', '.join(EVENT_STATUSES)}."

    if "visibility" in payload:
        visibility = str(merged.get("visibility") or "full").strip()
        if visibility not in SCHEDULE_VISIBILITIES:
            return None, "Invalid visibility preference."

    for field in ("memberId", "assignedToId"):
        err = _validate_member_ref(merged.get(field), member_ids, field)
        if err:
            return None, err

    if "reminderMinutes" in payload:
        try:
            reminder = int(merged.get("reminderMinutes"))
        except (TypeError, ValueError):
            return None, "reminderMinutes must be an integer."
        if reminder < 0 or reminder > 10080:
            return None, "reminderMinutes must be between 0 and 10080."
        merged["reminderMinutes"] = reminder

    merged["title"] = title
    merged["date"] = date_str
    merged["startTime"] = start_time
    merged["endTime"] = end_time
    merged["notes"] = str(merged.get("notes") or "").strip()[:400]
    return merged, None


def validate_task_update_payload(
    existing: Dict[str, Any],
    payload: Dict[str, Any],
    household_members: List[Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and merge a partial household-task update. Returns the full merged task."""
    merged = dict(existing)
    for key in _TASK_PATCH_KEYS:
        if key in payload:
            merged[key] = payload[key]

    member_ids = {m.get("id") for m in household_members}

    title = str(merged.get("title") or "").strip()
    if not title:
        return None, "Task title is required."
    if len(title) > 140:
        return None, "Task title must be 140 characters or fewer."

    due_date = str(merged.get("dueDate") or "").strip()
    if due_date and not _is_valid_iso_date(due_date):
        return None, "dueDate must be a valid YYYY-MM-DD date."

    if "priority" in payload:
        priority = str(merged.get("priority") or "Medium").strip()
        if priority not in TASK_PRIORITIES:
            return None, f"Invalid priority. Must be one of: {', '.join(TASK_PRIORITIES)}."

    if "status" in payload:
        status = str(merged.get("status") or "").strip()
        if status not in TASK_STATUSES:
            return None, f"Invalid status. Must be one of: {', '.join(TASK_STATUSES)}."

    err = _validate_member_ref(merged.get("assignedToId"), member_ids, "assignedToId")
    if err:
        return None, err

    merged["title"] = title
    merged["dueDate"] = due_date or str(existing.get("dueDate") or "")
    merged["notes"] = str(merged.get("notes") or "").strip()[:400]
    merged["accepted"] = bool(merged.get("accepted", existing.get("accepted", False)))
    return merged, None


def _to_minutes(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    h = int(parts[0])
    m = int(parts[1]) if len(parts) > 1 else 0
    return h * 60 + m


def _to_hhmm(minutes: int) -> str:
    minutes = max(0, min(23 * 60 + 59, minutes))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _format_12h(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}"


def _add_days_iso(date_str: str, days: int) -> str:
    dt = datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=days)
    return dt.strftime("%Y-%m-%d")


def _weekday_code(date_str: str) -> str:
    return WEEKDAYS[datetime.strptime(date_str, "%Y-%m-%d").weekday()]


def schedule_occurs_on_date(entry: Dict[str, Any], target_date: str) -> bool:
    """Return True if a personal schedule entry starts an occurrence on target_date."""
    if not entry.get("isRecurring"):
        anchor = entry.get("date") or entry.get("startDate") or ""
        return bool(anchor and target_date == anchor)

    start_date = entry.get("startDate") or entry.get("date") or ""
    if not start_date or target_date < start_date:
        return False

    end_date = entry.get("endDate")
    if end_date and target_date > end_date:
        return False

    weekdays = [str(w).lower() for w in (entry.get("weekdays") or [])]
    if not weekdays:
        return False
    return _weekday_code(target_date) in weekdays


def event_occurs_on_date(event: Dict[str, Any], target_date: str) -> bool:
    """Return True if a household calendar event starts an occurrence on target_date."""
    ev_date = event.get("date") or ""
    if not ev_date:
        return False
    rec = (event.get("recurrence") or "none").lower()
    if rec == "none":
        return target_date == ev_date
    if target_date < ev_date:
        return False
    if target_date == ev_date:
        return True
    if rec == "daily":
        return True
    if rec == "weekdays":
        return datetime.strptime(target_date, "%Y-%m-%d").weekday() < 5
    if rec == "weekly":
        return (
            datetime.strptime(target_date, "%Y-%m-%d").weekday()
            == datetime.strptime(ev_date, "%Y-%m-%d").weekday()
        )
    if rec == "monthly":
        return int(target_date[8:10]) == int(ev_date[8:10])
    return target_date == ev_date


def get_intervals_on_date(
    item: Dict[str, Any],
    target_date: str,
    is_personal_schedule: bool = False,
) -> List[Tuple[int, int, bool]]:
    """
    Return [(start_mins, end_mins, is_overnight)] active on target_date in [0, 1440].
    Overnight entries (endTime <= startTime) split across start_date [start, 1440)
    and next_date [0, end).
    """
    start_mins = _to_minutes(item["startTime"])
    end_mins = _to_minutes(item["endTime"])
    occurs = schedule_occurs_on_date if is_personal_schedule else event_occurs_on_date
    intervals: List[Tuple[int, int, bool]] = []

    if end_mins > start_mins:
        if occurs(item, target_date):
            intervals.append((start_mins, end_mins, False))
    else:
        if occurs(item, target_date):
            intervals.append((start_mins, 1440, True))
        prev_date = _add_days_iso(target_date, -1)
        if occurs(item, prev_date) and end_mins > 0:
            intervals.append((0, end_mins, True))

    return intervals


def normalize_request_segments(
    date_str: str,
    start_time: str,
    end_time: str,
    buffer_mins: int = 0,
) -> List[Tuple[str, int, int]]:
    """
    Split a requested (date, startTime, endTime) window (with optional buffer)
    into per-date [seg_start, seg_end) segments inside [0, 1440], handling overnight
    windows and midnight-crossing travel buffers.
    """
    s = _to_minutes(start_time)
    e = _to_minutes(end_time)
    if e <= s:
        e += 1440
    ws = s - buffer_mins
    we = e + buffer_mins

    segments: List[Tuple[str, int, int]] = []
    for day_offset in (-1, 0, 1, 2):
        day_start = day_offset * 1440
        day_end = (day_offset + 1) * 1440
        lo = max(ws, day_start)
        hi = min(we, day_end)
        if lo < hi:
            segments.append((_add_days_iso(date_str, day_offset), lo - day_start, hi - day_start))
    return segments


def _parse_time_token(token: str) -> Optional[str]:
    """Parse strings like '5:30 PM', '8 PM', '17:30', 'after 5' into HH:MM."""
    match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", token.lower())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif meridiem is None and 1 <= hour <= 7:
        # Household evening context heuristic when AM/PM omitted for 1..7
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def detect_conflicts(
    events: List[Dict[str, Any]],
    member_id: str,
    date_str: str,
    start_time: str,
    end_time: str,
    travel_buffer_mins: int = 15,
    exclude_event_id: Optional[str] = None,
    personal_schedules: Optional[List[Dict[str, Any]]] = None,
    exclude_schedule_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Deterministic conflict checker across household calendar events and personal schedules,
    handling recurring schedules, overnight entries, and travel buffers.
    """
    segments = normalize_request_segments(date_str, start_time, end_time, travel_buffer_mins)
    conflicts: List[Dict[str, Any]] = []
    seen_keys = set()

    for seg_date, req_start, req_end in segments:
        for ev in events:
            if exclude_event_id and ev.get("id") == exclude_event_id:
                continue
            involved = ev.get("memberId") == member_id or ev.get("assignedToId") == member_id
            if not involved:
                continue
            for ev_start, ev_end, is_overnight in get_intervals_on_date(ev, seg_date, is_personal_schedule=False):
                if req_start < ev_end and req_end > ev_start:
                    key = ("event", ev["id"])
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    overnight_note = " (overnight)" if is_overnight else ""
                    conflicts.append(
                        {
                            "eventId": ev["id"],
                            "source": "calendar_event",
                            "visibility": ev.get("visibility", "full"),
                            "title": ev["title"],
                            "startTime": ev["startTime"],
                            "endTime": ev["endTime"],
                            "reason": (
                                f"Overlaps with '{ev['title']}' ({_format_12h(ev['startTime'])} - "
                                f"{_format_12h(ev['endTime'])}{overnight_note}) including {travel_buffer_mins}m travel buffer."
                            ),
                        }
                    )

        for sched in (personal_schedules or []):
            if exclude_schedule_id and sched.get("id") == exclude_schedule_id:
                continue
            if sched.get("memberId") != member_id:
                continue
            if sched.get("entryType", "busy") == "available":
                continue
            for sc_start, sc_end, is_overnight in get_intervals_on_date(sched, seg_date, is_personal_schedule=True):
                if req_start < sc_end and req_end > sc_start:
                    key = ("schedule", sched["id"])
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    overnight_note = " (overnight)" if is_overnight else ""
                    vis = sched.get("visibility", "full")
                    is_redacted = bool(sched.get("isRedacted")) or vis in ("private", "busy_only")
                    display_title = (
                        "Private schedule commitment"
                        if vis == "private"
                        else "Busy commitment"
                        if is_redacted
                        else sched["title"]
                    )
                    conflicts.append(
                        {
                            "eventId": sched["id"],
                            "source": "personal_schedule",
                            "visibility": vis,
                            "title": display_title,
                            "startTime": sched["startTime"],
                            "endTime": sched["endTime"],
                            "reason": (
                                f"Overlaps with personal schedule '{display_title}' "
                                f"({_format_12h(sched['startTime'])} - {_format_12h(sched['endTime'])}{overnight_note})"
                                + (f" including {travel_buffer_mins}m travel buffer." if travel_buffer_mins > 0 else ".")
                            ),
                        }
                    )

    return conflicts


def has_declared_availability(
    personal_schedules: List[Dict[str, Any]],
    member_id: str,
    date_str: str,
    start_time: str,
    end_time: str,
) -> bool:
    """
    Return True only if the member has explicitly declared 'available' personal schedule
    window(s) covering the entire requested time window. Missing data returns False.
    """
    core_segments = normalize_request_segments(date_str, start_time, end_time, 0)
    if not core_segments:
        return False

    avail_entries = [
        s
        for s in personal_schedules
        if s.get("memberId") == member_id and s.get("entryType") == "available"
    ]
    if not avail_entries:
        return False

    for seg_date, req_start, req_end in core_segments:
        day_intervals: List[Tuple[int, int]] = []
        for entry in avail_entries:
            for a_start, a_end, _ in get_intervals_on_date(entry, seg_date, is_personal_schedule=True):
                day_intervals.append((a_start, a_end))

        if not day_intervals:
            return False

        day_intervals.sort()
        merged: List[List[int]] = []
        for a_start, a_end in day_intervals:
            if merged and a_start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], a_end)
            else:
                merged.append([a_start, a_end])

        if not any(ms <= req_start and me >= req_end for ms, me in merged):
            return False

    return True


def evaluate_member_availability(
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    date_str: str,
    start_time: str,
    end_time: str,
    require_adult: bool = True,
    travel_buffer_mins: int = 15,
    personal_schedules: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Rank household members using strict 3-state availability:
    - Busy: overlapping calendar event or busy personal schedule entry
    - Available: explicitly declared available for the slot with zero conflicts
    - Unknown: no conflict and no declared availability (never defaulted to Available)
    """
    schedules = personal_schedules or []
    candidates = []
    for m in members:
        if require_adult and m.get("role") == "Child":
            continue
        conflicts = detect_conflicts(
            events,
            m["id"],
            date_str,
            start_time,
            end_time,
            travel_buffer_mins=travel_buffer_mins,
            personal_schedules=schedules,
        )
        explicitly_available = has_declared_availability(
            schedules, m["id"], date_str, start_time, end_time
        )
        if conflicts:
            state = "Busy"
        elif explicitly_available:
            state = "Available"
        else:
            state = "Unknown"

        day_events = [
            e
            for e in events
            if (e.get("memberId") == m["id"] or e.get("assignedToId") == m["id"])
            and get_intervals_on_date(e, date_str, is_personal_schedule=False)
        ]
        day_schedules = [
            s
            for s in schedules
            if s.get("memberId") == m["id"]
            and s.get("entryType", "busy") != "available"
            and get_intervals_on_date(s, date_str, is_personal_schedule=True)
        ]
        load_count = len(day_events) + len(day_schedules)
        score = (100 if state == "Available" else 0 if state == "Unknown" else -100) - load_count * 5
        candidates.append(
            {
                "member": m,
                "availabilityState": state,
                "available": state == "Available",
                "conflicts": conflicts,
                "dayLoadCount": load_count,
                "score": score,
            }
        )
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _entry_overlaps_on_date(
    sched: Dict[str, Any],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    check_date: str,
) -> List[Dict[str, Any]]:
    """Find busy commitments overlapping a personal schedule entry on check_date."""
    if not get_intervals_on_date(sched, check_date, is_personal_schedule=True):
        return []
    return detect_conflicts(
        events,
        sched["memberId"],
        check_date,
        sched["startTime"],
        sched["endTime"],
        travel_buffer_mins=0,
        personal_schedules=personal_schedules,
        exclude_schedule_id=sched.get("id"),
    )


def build_household_availability_overview(
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    date_str: str,
    start_time: str,
    end_time: str,
    travel_buffer_mins: int = 0,
) -> Dict[str, Any]:
    """
    Build the full Household Availability Overview for a queried time window:
    - Expects caller-filtered events and personal_schedules so visibility rules are respected.
    - Computes Available / Busy / Unknown strictly from actual schedule entries.
    - Separates declared available windows from busy commitments.
    - Never hides an available window that overlaps a busy commitment; flags conflicts separately.
    """
    member_overviews: List[Dict[str, Any]] = []

    for m in members:
        mid = m["id"]
        member_scheds = [s for s in personal_schedules if s.get("memberId") == mid]
        raw_avail = [s for s in member_scheds if s.get("entryType") == "available"]
        raw_busy_scheds = [s for s in member_scheds if s.get("entryType", "busy") != "available"]
        raw_events = [
            e for e in events if e.get("memberId") == mid or e.get("assignedToId") == mid
        ]

        queried_conflicts = detect_conflicts(
            events,
            mid,
            date_str,
            start_time,
            end_time,
            travel_buffer_mins=travel_buffer_mins,
            personal_schedules=personal_schedules,
        )
        explicitly_available = has_declared_availability(
            personal_schedules, mid, date_str, start_time, end_time
        )

        if queried_conflicts:
            status = "Busy"
        elif explicitly_available:
            status = "Available"
        else:
            status = "Unknown"

        available_windows: List[Dict[str, Any]] = []
        for s in raw_avail:
            matches_date = bool(get_intervals_on_date(s, date_str, is_personal_schedule=True))
            covers_window = (
                matches_date
                and has_declared_availability([s], mid, date_str, start_time, end_time)
            )
            anchor_check_date = (
                date_str
                if matches_date
                else (s.get("date") or s.get("startDate") or date_str)
            )
            overlapping_busy = _entry_overlaps_on_date(
                s, events, personal_schedules, anchor_check_date
            )
            available_windows.append(
                {
                    "id": s["id"],
                    "memberId": mid,
                    "title": s["title"],
                    "category": s.get("category", "Personal"),
                    "date": s.get("date", ""),
                    "startTime": s["startTime"],
                    "endTime": s["endTime"],
                    "isRecurring": bool(s.get("isRecurring")),
                    "weekdays": list(s.get("weekdays") or []),
                    "startDate": s.get("startDate") or s.get("date") or "",
                    "endDate": s.get("endDate"),
                    "visibility": s.get("visibility", "full"),
                    "isRedacted": bool(s.get("isRedacted")),
                    "matchesQueriedDate": matches_date,
                    "coversQueriedWindow": covers_window,
                    "hasConflict": len(overlapping_busy) > 0,
                    "overlappingConflicts": overlapping_busy,
                }
            )

        busy_commitments: List[Dict[str, Any]] = []
        for s in raw_busy_scheds:
            overlaps_query = any(
                c.get("eventId") == s["id"] and c.get("source") == "personal_schedule"
                for c in queried_conflicts
            )
            busy_commitments.append(
                {
                    "id": s["id"],
                    "source": "personal_schedule",
                    "memberId": mid,
                    "title": s["title"],
                    "category": s.get("category", "Other"),
                    "date": s.get("date", ""),
                    "startTime": s["startTime"],
                    "endTime": s["endTime"],
                    "isRecurring": bool(s.get("isRecurring")),
                    "weekdays": list(s.get("weekdays") or []),
                    "startDate": s.get("startDate") or s.get("date") or "",
                    "endDate": s.get("endDate"),
                    "visibility": s.get("visibility", "full"),
                    "isRedacted": bool(s.get("isRedacted")),
                    "overlapsQueriedWindow": overlaps_query,
                }
            )

        for ev in raw_events:
            overlaps_query = any(
                c.get("eventId") == ev["id"] and c.get("source") == "calendar_event"
                for c in queried_conflicts
            )
            busy_commitments.append(
                {
                    "id": ev["id"],
                    "source": "calendar_event",
                    "memberId": mid,
                    "title": ev["title"],
                    "category": ev.get("category", "Family"),
                    "date": ev.get("date", ""),
                    "startTime": ev["startTime"],
                    "endTime": ev["endTime"],
                    "isRecurring": ev.get("recurrence", "none") != "none",
                    "recurrence": ev.get("recurrence", "none"),
                    "weekdays": [],
                    "startDate": ev.get("date", ""),
                    "endDate": None,
                    "visibility": ev.get("visibility", "full"),
                    "isRedacted": bool(ev.get("isRedacted")),
                    "overlapsQueriedWindow": overlaps_query,
                }
            )

        if status == "Busy":
            detail = queried_conflicts[0]["reason"]
        elif status == "Available":
            detail = f"Available for {_format_12h(start_time)} - {_format_12h(end_time)} on {date_str}"
        elif available_windows:
            detail = (
                f"Unknown for {_format_12h(start_time)} - {_format_12h(end_time)} on {date_str} "
                f"({len(available_windows)} declared window(s) at other times)"
            )
        else:
            detail = "No availability declared"

        member_overviews.append(
            {
                "memberId": mid,
                "name": m.get("name", ""),
                "displayName": m.get("displayName", m.get("name", "")),
                "role": m.get("role", "Member"),
                "status": status,
                "detail": detail,
                "availableWindows": available_windows,
                "busyCommitments": busy_commitments,
                "queriedConflicts": queried_conflicts,
                "hasWindowOverlapConflict": any(w["hasConflict"] for w in available_windows),
            }
        )

    return {
        "date": date_str,
        "startTime": start_time,
        "endTime": end_time,
        "members": member_overviews,
    }


def _resolve_date_from_text(text: str, reference_date: str) -> Tuple[str, str]:
    lower = text.lower()
    base = datetime.strptime(reference_date, "%Y-%m-%d")
    if "tomorrow" in lower:
        d = base + timedelta(days=1)
        return d.strftime("%Y-%m-%d"), "tomorrow"
    if "today" in lower or "tonight" in lower:
        return reference_date, "today"
    weekday_names = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }
    for name, idx in weekday_names.items():
        if name in lower:
            days_ahead = (idx - base.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            d = base + timedelta(days=days_ahead)
            return d.strftime("%Y-%m-%d"), name.capitalize()
    return reference_date, "today"


_BEDROCK_INTENTS = {
    "assign_task",
    "reschedule_event",
    "create_event",
    "bill_lookup",
    "schedule_summary",
    "general_question",
}

_BEDROCK_SYSTEM_PROMPT = (
    "You are the GharWise AI Family Coordinator intent extractor for a household app. "
    "Output ONLY a single JSON object with no prose and no markdown. Schema: "
    '{"intent": "assign_task|reschedule_event|create_event|bill_lookup|schedule_summary|general_question", '
    '"taskTitle": string|null, "memberName": string|null, "beneficiaryName": string|null, '
    '"eventTitle": string|null, "date": "YYYY-MM-DD"|null, "startTime": "HH:MM"|null, '
    '"endTime": "HH:MM"|null, "count": integer|null, "explanation": string|null}. '
    "Rules: use assign_task when the user asks who should do a task or assignment; "
    "reschedule_event when moving or finding another time for an existing event; "
    "create_event for brand-new calendar entries; bill_lookup for bill/payment questions; "
    "schedule_summary for 'what is planned' questions; general_question otherwise. "
    "memberName and beneficiaryName must exactly match names in householdContext.members. "
    "Never output availability states, scores, member ids, or execute any action. "
    "Never invent people, dates, or events that are not in the context or instruction."
)


def _validate_bedrock_spec(
    raw: Any,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    reference_date: str,
) -> Optional[Dict[str, Any]]:
    """
    Validate provider supplied JSON extraction into a safe intent spec.
    Returns None for malformed output or unsupported intents so the caller
    falls back to deterministic NLP handling.
    """
    if not isinstance(raw, dict):
        return None
    intent = str(raw.get("intent") or "").strip()
    if intent not in _BEDROCK_INTENTS:
        return None

    def _clean_str(key: str, max_len: int = 140) -> Optional[str]:
        val = raw.get(key)
        if not isinstance(val, str):
            return None
        val = val.strip()
        return val[:max_len] if val else None

    def _resolve_member(name: Optional[str]) -> Optional[str]:
        if not name:
            return None
        low = name.strip().lower()
        for m in members:
            if (m.get("name") or "").strip().lower() == low or (
                m.get("displayName") or ""
            ).strip().lower() == low:
                return m["id"]
        return None

    member_name = _clean_str("memberName")
    beneficiary_name = _clean_str("beneficiaryName")
    event_title = _clean_str("eventTitle")
    task_title = _clean_str("taskTitle")

    spec: Dict[str, Any] = {
        "intent": intent,
        "memberId": _resolve_member(member_name),
        "beneficiaryId": _resolve_member(beneficiary_name),
        "memberName": member_name,
        "beneficiaryName": beneficiary_name,
        "eventTitle": event_title,
        "taskTitle": task_title,
    }

    raw_date = raw.get("date")
    if isinstance(raw_date, str) and _is_valid_iso_date(raw_date.strip()):
        spec["date"] = raw_date.strip()

    for key in ("startTime", "endTime"):
        val = raw.get(key)
        if isinstance(val, str) and _is_valid_hhmm(val.strip()):
            spec[key] = val.strip()

    raw_count = raw.get("count")
    if isinstance(raw_count, int) and not isinstance(raw_count, bool):
        spec["count"] = max(1, min(5, raw_count))

    explanation = raw.get("explanation")
    if isinstance(explanation, str) and explanation.strip():
        spec["explanation"] = explanation.strip()[:500]

    return spec


# Backwards-compatible name for the shared provider-independent validator.
_validate_intent_spec = _validate_bedrock_spec


def _call_bedrock_if_configured(
    instruction: str,
    context_summary: Dict[str, Any],
    config: Any,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    reference_date: str,
) -> Optional[Dict[str, Any]]:
    """
    Invoke Amazon Bedrock Converse API for NLU/intent extraction only.
    Output is strictly validated into an intent spec; Bedrock never decides
    availability, conflicts, or executes actions. Returns None on any failure.
    """
    if not getattr(config, "is_bedrock_configured", False):
        return None
    try:
        import boto3  # type: ignore

        client = boto3.client("bedrock-runtime", region_name=config.aws_region)
        response = client.converse(
            modelId=config.bedrock_model_id,
            system=[{"text": _BEDROCK_SYSTEM_PROMPT}],
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "text": json.dumps(
                                {"instruction": instruction, "householdContext": context_summary}
                            )
                        }
                    ],
                }
            ],
            inferenceConfig={"temperature": 0.1, "maxTokens": 600},
        )
        text = response["output"]["message"]["content"][0]["text"]
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        return _validate_bedrock_spec(
            json.loads(match.group(0)), members, events, reference_date
        )
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------
# Provider-independent intent extraction


def _call_llm_if_configured(
    instruction: str,
    context_summary: Dict[str, Any],
    config: Any,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    reference_date: str,
) -> Optional[Dict[str, Any]]:
    """Return a validated intent or None to activate deterministic NLP."""
    if config is None:
        return None
    try:
        from backend.llm_providers import make_provider

        provider_name = getattr(config, "llm_provider", None)
        if provider_name is None and getattr(config, "is_bedrock_configured", False):
            provider_name = "bedrock"  # compatibility with existing config callers
        if provider_name == "bedrock" and not getattr(config, "is_bedrock_configured", False):
            return None
        if not provider_name:
            return None
        provider = make_provider(config)
        if provider is None:
            return None
        provider_context = context_summary
        use_tara_rich = False
        if provider_name == "gemini":
            if "taraContext" in context_summary and hasattr(provider, "extract_tara"):
                provider_context = context_summary["taraContext"]
                use_tara_rich = True
            else:
                provider_context = {
                    "referenceDate": context_summary.get("referenceDate"),
                    "members": [
                        {"name": m.get("name"), "role": m.get("role")}
                        for m in context_summary.get("members", [])
                    ],
                    "eventsOnDate": [
                        {k: event.get(k) for k in ("title", "date", "startTime", "endTime")}
                        for event in context_summary.get("eventsOnDate", [])
                    ],
                }
        if use_tara_rich:
            raw = provider.extract_tara(instruction, provider_context)
            validated = validate_tara_spec(raw, members, events, reference_date)
        else:
            raw = provider.extract(instruction, provider_context)
            validated = _validate_intent_spec(raw, members, events, reference_date)
        if validated is not None:
            validated["_provider"] = provider_name
        return validated
    except Exception:
        # Avoid logging provider errors, which can include prompt details.
        return None


# ---------------------------------------------------------------------------
# Phase 2: structured recommendations, generic assignment, rescheduling, scan
# ---------------------------------------------------------------------------


def _build_recommendation(
    candidate: Dict[str, Any],
    action: Dict[str, Any],
    explanation: str,
) -> Dict[str, Any]:
    member = candidate["member"]
    return {
        "memberId": member["id"],
        "memberName": member.get("name", ""),
        "role": member.get("role", "Member"),
        "date": action.get("date"),
        "startTime": action.get("startTime"),
        "endTime": action.get("endTime"),
        "score": candidate.get("score"),
        "dayLoadCount": candidate.get("dayLoadCount"),
        "availabilityState": candidate.get("availabilityState", "Unknown"),
        "conflicts": (candidate.get("conflicts") or [])[:3],
        "explanation": explanation,
        "requiresConfirmation": True,
        "action": action,
    }


def _assignment_action(
    title: str,
    member_id: str,
    date_str: str,
    start_time: Optional[str],
    end_time: Optional[str],
    beneficiary_id: Optional[str] = None,
) -> Dict[str, Any]:
    action: Dict[str, Any] = {
        "type": "assign_responsibility",
        "title": title,
        "assignedToId": member_id,
        "date": date_str,
        "priority": "High",
    }
    if beneficiary_id:
        action["beneficiaryId"] = beneficiary_id
    if start_time:
        action["startTime"] = start_time
        action["endTime"] = end_time or _to_hhmm(_to_minutes(start_time) + 45)
    return action


def _evaluate_day_level(
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    date_str: str,
) -> List[Dict[str, Any]]:
    """
    Day-level availability for requests without a specific time:
    Available = at least one declared 'available' window that day with zero conflicts.
    Busy = declared windows all conflict, or the member has commitments but no free window.
    Unknown = no declared availability information at all.
    """
    candidates = []
    for m in members:
        if m.get("role") == "Child":
            continue
        mid = m["id"]
        avail_entries = [
            s
            for s in personal_schedules
            if s.get("memberId") == mid
            and s.get("entryType") == "available"
            and get_intervals_on_date(s, date_str, is_personal_schedule=True)
        ]
        best_window: Optional[Dict[str, Any]] = None
        best_conflicts: List[Dict[str, Any]] = []
        for s in avail_entries:
            conf = detect_conflicts(
                events,
                mid,
                date_str,
                s["startTime"],
                s["endTime"],
                travel_buffer_mins=15,
                personal_schedules=personal_schedules,
                exclude_schedule_id=s.get("id"),
            )
            if not conf and best_window is None:
                best_window = s
                best_conflicts = []
            elif conf and best_window is None:
                best_conflicts = conf

        day_events = [
            e
            for e in events
            if (e.get("memberId") == mid or e.get("assignedToId") == mid)
            and get_intervals_on_date(e, date_str, is_personal_schedule=False)
        ]
        day_busy = [
            s
            for s in personal_schedules
            if s.get("memberId") == mid
            and s.get("entryType", "busy") != "available"
            and get_intervals_on_date(s, date_str, is_personal_schedule=True)
        ]
        load_count = len(day_events) + len(day_busy)

        if best_window is not None:
            state = "Available"
            conflicts = []
        elif avail_entries:
            state = "Busy"
            conflicts = best_conflicts
        elif load_count > 0:
            state = "Busy"
            conflicts = []
        else:
            state = "Unknown"
            conflicts = []

        score = (100 if state == "Available" else 0 if state == "Unknown" else -100) - load_count * 5
        candidates.append(
            {
                "member": m,
                "availabilityState": state,
                "available": state == "Available",
                "conflicts": conflicts,
                "dayLoadCount": load_count,
                "score": score,
                "bestWindow": best_window,
            }
        )
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _evaluate_period(
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    dates: List[str],
) -> List[Dict[str, Any]]:
    """
    Multi-day workload ranking (e.g. 'least workload this week').
    Available = at least one conflict-free declared window across the period.
    Unknown = no qualifying declared availability (never assumed free).
    Ranked by availability state first, then score.
    """
    candidates = []
    for m in members:
        if m.get("role") == "Child":
            continue
        mid = m["id"]
        load_count = 0
        has_window = False
        for d in dates:
            load_count += sum(
                1
                for e in events
                if (e.get("memberId") == mid or e.get("assignedToId") == mid)
                and get_intervals_on_date(e, d, is_personal_schedule=False)
            )
            load_count += sum(
                1
                for s in personal_schedules
                if s.get("memberId") == mid
                and s.get("entryType", "busy") != "available"
                and get_intervals_on_date(s, d, is_personal_schedule=True)
            )
            for s in personal_schedules:
                if (
                    s.get("memberId") == mid
                    and s.get("entryType") == "available"
                    and get_intervals_on_date(s, d, is_personal_schedule=True)
                ):
                    conf = detect_conflicts(
                        events,
                        mid,
                        d,
                        s["startTime"],
                        s["endTime"],
                        travel_buffer_mins=15,
                        personal_schedules=personal_schedules,
                        exclude_schedule_id=s.get("id"),
                    )
                    if not conf:
                        has_window = True
        state = "Available" if has_window else "Unknown"
        score = (100 if state == "Available" else 0) - load_count * 5
        candidates.append(
            {
                "member": m,
                "availabilityState": state,
                "available": state == "Available",
                "conflicts": [],
                "dayLoadCount": load_count,
                "score": score,
                "bestWindow": None,
            }
        )
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _clean_assignment_title(instruction: str, lower: str) -> str:
    """Strip question/assignment scaffolding to derive a task title."""
    title = instruction.strip().rstrip("?").strip()
    patterns = [
        r"^(who|what)\s+(should|can|could|would|will|do|does|is|are|has|have)\s+",
        r"^(please\s+)?(assign|find|pick)\s+(someone|a\s+\w+|me)?\s*(to\s+)?",
        r"^who\s+has\s+the\s+least\s+workload[\s\S]*$",
    ]
    for pat in patterns:
        title = re.sub(pat, "", title, flags=re.IGNORECASE).strip()
    title = re.sub(
        r"\b(this|next)\s+(weekend|week|month|morning|evening|afternoon|night)\b.*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()
    title = re.sub(
        r"\b(on|for|at)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today|tonight)\b.*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()
    title = re.sub(r"\s+(this|next)\s+(weekend|week)\s*$", "", title, flags=re.IGNORECASE).strip()
    if not title or len(title) < 3:
        title = "Household responsibility"
    return title[:1].upper() + title[1:]


def _detect_beneficiary(lower: str, members: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for m in members:
        name = (m.get("name") or "").strip().lower()
        if name and len(name) > 2 and name in lower:
            return m
    return None


def _assignment_question(lower: str) -> bool:
    return any(
        k in lower
        for k in (
            "who should",
            "who can",
            "who could",
            "who would",
            "who is free",
            "who's free",
            "who is available",
            "who's available",
            "who has the least",
            "least workload",
            "workload",
            "assign someone",
            "find someone",
            "someone to",
            "please arrange",
            "arrange grocery",
            "arrange shopping",
            "handle grocery",
            "handle the groceries",
            "who will handle",
            "take care of",
        )
    )


def _engine_for_spec(spec: Optional[Dict[str, Any]]) -> str:
    if not spec:
        return "deterministic-nlp-fallback"
    return "google-gemini" if spec.get("_provider") == "gemini" else "amazon-bedrock"


def _handle_assignment_request(
    instruction: str,
    lower: str,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    reference_date: str,
    spec: Optional[Dict[str, Any]] = None,
    tasks: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Generic 'who should do X' assignment with multi-candidate recommendations."""
    spec = spec or {}
    target_date, date_label = _resolve_date_from_text(instruction, reference_date)
    if spec.get("date") and _is_valid_iso_date(spec["date"]):
        target_date = spec["date"]
        date_label = target_date

    period_mode = any(k in lower for k in ("this week", "next week", "workload", "least busy"))
    time_matches = re.findall(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", lower)
    start_time: Optional[str] = spec.get("startTime")
    end_time: Optional[str] = spec.get("endTime")
    if not start_time and time_matches:
        start_time = _parse_time_token(time_matches[-1])
    if start_time and not end_time:
        end_time = _to_hhmm(_to_minutes(start_time) + 45)

    title = (spec.get("taskTitle") or "").strip() or _clean_assignment_title(instruction, lower)
    beneficiary = None
    if spec.get("beneficiaryId"):
        beneficiary = next((m for m in members if m["id"] == spec["beneficiaryId"]), None)
    if beneficiary is None:
        beneficiary = _detect_beneficiary(lower, members)
    # A mentioned member is the beneficiary (e.g. 'take Mom to her appointment' or 'pick up Dad'),
    # unless the instruction is clearly about that member doing the task.
    if beneficiary and any(k in lower for k in ("take ", "pick up", "pickup", "drop off", "drive ")):
        beneficiary_id = beneficiary["id"]
    else:
        beneficiary_id = None

    eligible_members = members
    if beneficiary_id and any(k in lower for k in ("pick up", "pickup", "drop off")):
        other_adults = [m for m in members if m.get("role") != "Child" and m.get("id") != beneficiary_id]
        if other_adults:
            eligible_members = [m for m in members if m.get("id") != beneficiary_id]

    if period_mode:
        base = datetime.strptime(target_date, "%Y-%m-%d")
        monday = base - timedelta(days=base.weekday())
        dates = [_add_days_iso(monday.strftime("%Y-%m-%d"), i) for i in range(7)]
        ranked = _evaluate_period(eligible_members, events, personal_schedules, dates)
        window_label = f"week of {monday.strftime('%b %d')}"
    elif start_time and end_time:
        ranked = evaluate_member_availability(
            eligible_members,
            events,
            target_date,
            start_time,
            end_time,
            require_adult=True,
            travel_buffer_mins=15,
            personal_schedules=personal_schedules,
        )
        window_label = f"{date_label} at {_format_12h(start_time)}"
    else:
        ranked = _evaluate_day_level(eligible_members, events, personal_schedules, target_date)
        window_label = date_label

    if tasks:
        workloads = compute_fairness_penalties(eligible_members, tasks, events, target_date)
        for c in ranked:
            w = workloads.get(c["member"]["id"]) or {}
            open_cnt = int(w.get("openTaskCount") or 0)
            effort = float(w.get("effortScore") or 0.0)
            c["openTaskCount"] = open_cnt
            c["score"] = round(c["score"] - min(25.0, effort * 1.5), 1)
        ranked.sort(key=lambda c: c["score"], reverse=True)

    recommendations = []
    for c in ranked[:3]:
        action = _assignment_action(
            title,
            c["member"]["id"],
            target_date,
            start_time if not period_mode else None,
            end_time if not period_mode else None,
            beneficiary_id=beneficiary_id,
        )
        if period_mode:
            action.pop("startTime", None)
            action.pop("endTime", None)
        name = c["member"].get("name", "")
        load_note = f" with {c['dayLoadCount']} existing commitment(s)" if c.get("dayLoadCount") else ""
        if c["availabilityState"] == "Available":
            why = f"{name} has confirmed availability{load_note}."
        elif c["availabilityState"] == "Busy":
            why = f"{name} has conflicting commitments{load_note}."
        else:
            why = f"{name}'s availability is unknown{load_note}; they must confirm before accepting."
        recommendations.append(_build_recommendation(c, action, why))

    best = next((c for c in ranked if c["available"]), None)
    busy_names = [c["member"]["name"] for c in ranked if c["availabilityState"] == "Busy"]
    unknown_names = [c["member"]["name"] for c in ranked if c["availabilityState"] == "Unknown"]

    if best:
        best_name = best["member"]["name"]
        best_action = _assignment_action(
            title,
            best["member"]["id"],
            target_date,
            start_time if not period_mode else None,
            end_time if not period_mode else None,
            beneficiary_id=beneficiary_id,
        )
        if period_mode:
            best_action.pop("startTime", None)
            best_action.pop("endTime", None)
        excluded = []
        if busy_names:
            excluded.append(f"{', '.join(busy_names)} has a conflict")
        if unknown_names:
            excluded.append(f"{', '.join(unknown_names)} has unknown availability")
        status_note = f"; excluded: {'; '.join(excluded)}" if excluded else ""
        prompt = (
            f"Would you like to assign {best_name} to '{title}' ({window_label})? "
            f"{best_name} has confirmed availability{status_note}."
        )
        reasoning = [
            f"Evaluated all adult household members for '{title}' on {window_label} using declared schedules, calendar events and workload.",
            f"{best_name} ranked highest with confirmed availability ({best['member'].get('role', 'Member')}).",
            *(
                [f"Excluded {', '.join(busy_names)} due to overlapping commitments."]
                if busy_names
                else []
            ),
            *(
                [f"Did not assume availability for {', '.join(unknown_names)} — their status is Unknown."]
                if unknown_names
                else []
            ),
            "Confirmation required before any assignment is persisted.",
        ]
        if spec.get("explanation"):
            reasoning.insert(0, f"AI interpretation: {spec['explanation']}")
        return {
            "engine": _engine_for_spec(spec),
            "intent": "coordinate_assignment",
            "requiresConfirmation": True,
            "reply": prompt,
            "confirmationPrompt": prompt,
            "recommendedMemberId": best["member"]["id"],
            "recommendedMemberName": best_name,
            "reasoning": reasoning,
            "recommendations": recommendations,
            "proposedAction": best_action,
        }

    reply = (
        f"I cannot confidently assign '{title}' for {window_label} because no eligible adult "
        "has confirmed availability."
    )
    if busy_names:
        reply += f" Busy: {', '.join(busy_names)}."
    if unknown_names:
        reply += f" Unknown availability: {', '.join(unknown_names)} — ask them to declare availability in My Schedule."
    return {
        "engine": _engine_for_spec(spec),
        "intent": "availability_unknown",
        "requiresConfirmation": False,
        "reply": reply,
        "reasoning": [
            f"Checked declared availability, calendar events and workload for '{title}' on {window_label}.",
            "Unknown availability is never treated as free.",
        ],
        "recommendations": recommendations,
    }


def _find_event_for_reschedule(
    instruction: str,
    events: List[Dict[str, Any]],
    target_date: str,
    event_title_hint: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve which event the user wants to reschedule."""
    candidates = [e for e in events if e.get("date")]
    if not candidates:
        return None

    def _score(ev: Dict[str, Any]) -> int:
        title_words = {w for w in re.findall(r"[a-z]+", (ev.get("title") or "").lower()) if len(w) > 2}
        instr_words = set(re.findall(r"[a-z]+", instruction.lower()))
        score = len(title_words & instr_words)
        if event_title_hint:
            hint_words = {w for w in re.findall(r"[a-z]+", event_title_hint.lower()) if len(w) > 2}
            score += len(title_words & hint_words) * 2
        if ev.get("date") == target_date:
            score += 1
        return score

    scored = sorted(candidates, key=_score, reverse=True)
    if scored and _score(scored[0]) > 0:
        return scored[0]
    on_date = [e for e in candidates if e.get("date") == target_date]
    if len(on_date) == 1:
        return on_date[0]
    upcoming = [e for e in candidates if e.get("date", "") >= target_date]
    return upcoming[0] if len(upcoming) == 1 else None


def _handle_reschedule_request(
    instruction: str,
    lower: str,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    reference_date: str,
    spec: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Find conflict-free alternative slots for an existing event. Never mutates."""
    spec = spec or {}
    target_date, date_label = _resolve_date_from_text(instruction, reference_date)
    if spec.get("date") and _is_valid_iso_date(spec["date"]):
        target_date = spec["date"]
        date_label = target_date

    event = _find_event_for_reschedule(
        instruction, events, target_date, spec.get("eventTitle")
    )
    if event is None:
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "reschedule_options",
            "requiresConfirmation": False,
            "reply": "I couldn't tell which event you want to reschedule. Please mention the event name or date.",
            "reasoning": [
                "No calendar event matched the reschedule request unambiguously.",
                "GharWise will not guess which commitment to move.",
            ],
            "recommendations": [],
        }

    try:
        ev_start = _to_minutes(event["startTime"])
        ev_end = _to_minutes(event["endTime"])
    except Exception:
        ev_start, ev_end = 0, 0
    duration = ev_end - ev_start if ev_end > ev_start else 60
    if duration <= 0 or duration > 12 * 60:
        duration = 60

    involved_ids = {
        mid for mid in (event.get("memberId"), event.get("assignedToId")) if mid
    }
    involved_members = [m for m in members if m["id"] in involved_ids]
    if not involved_members and members:
        involved_members = [members[0]]

    all_free_required = "everyone" in lower and ("free" in lower or "available" in lower)
    count = spec.get("count")
    if not count:
        m = re.search(r"\b(\d|one|two|three|four|five)\b", lower)
        word_map = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}
        count = word_map.get(m.group(1), 3) if m else 3
    count = max(1, min(5, int(count)))

    recommendations = []
    day_start, day_end = 8 * 60, 20 * 60
    for slot_start in range(day_start, day_end - duration + 1, 30):
        slot_end = slot_start + duration
        if target_date == event.get("date") and slot_start == ev_start:
            continue  # skip the event's current slot
        slot_hhmm = _to_hhmm(slot_start)
        slot_end_hhmm = _to_hhmm(slot_end)

        member_states = []
        slot_conflicts = []
        for m in involved_members:
            mid = m["id"]
            conf = detect_conflicts(
                events,
                mid,
                target_date,
                slot_hhmm,
                slot_end_hhmm,
                travel_buffer_mins=15,
                personal_schedules=personal_schedules,
                exclude_event_id=event["id"],
            )
            declared = has_declared_availability(
                personal_schedules, mid, target_date, slot_hhmm, slot_end_hhmm
            )
            state = "Busy" if conf else ("Available" if declared else "Unknown")
            member_states.append((m, state))
            slot_conflicts.extend(conf)

        if any(st == "Busy" for _, st in member_states):
            continue
        if all_free_required and not all(st == "Available" for _, st in member_states):
            continue

        all_available = all(st == "Available" for _, st in member_states)
        unknown_count = sum(1 for _, st in member_states if st == "Unknown")
        primary = involved_members[0]
        state_label = "Available" if all_available else "Unknown"
        if all_free_required or all_available:
            why = f"All {len(involved_members)} involved member(s) have confirmed availability for this slot."
        else:
            why = (
                f"No conflicts for involved members, but {unknown_count} member(s) "
                "have not declared availability — confirm with them first."
            )
        action = {
            "type": "reschedule_event",
            "eventId": event["id"],
            "title": event.get("title", "Event"),
            "memberId": event.get("memberId"),
            "assignedToId": event.get("assignedToId"),
            "date": target_date,
            "startTime": slot_hhmm,
            "endTime": slot_end_hhmm,
        }
        candidate = {
            "member": primary,
            "availabilityState": state_label,
            "available": all_available,
            "conflicts": [],
            "dayLoadCount": 0,
            "score": (100 if all_available else 0) - unknown_count * 10,
        }
        recommendations.append(_build_recommendation(candidate, action, why))

    recommendations.sort(
        key=lambda r: (0 if r["availabilityState"] == "Available" else 1, r["action"]["startTime"])
    )
    # Prefer independent options. The 30-minute scan naturally produces many
    # overlapping windows, so choose a diverse set first and only backfill with
    # overlapping options when the requested count cannot otherwise be met.
    diverse: List[Dict[str, Any]] = []
    deferred: List[Dict[str, Any]] = []
    for candidate in recommendations:
        start = _to_minutes(candidate["action"]["startTime"])
        end = _to_minutes(candidate["action"]["endTime"])
        if any(
            start < _to_minutes(chosen["action"]["endTime"])
            and _to_minutes(chosen["action"]["startTime"]) < end
            for chosen in diverse
        ):
            deferred.append(candidate)
        else:
            diverse.append(candidate)
    recommendations = (diverse + deferred)[:count]

    ev_title = event.get("title", "the event")
    if not recommendations:
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "reschedule_options",
            "requiresConfirmation": False,
            "reply": (
                f"I couldn't find a conflict-free alternative for '{ev_title}' on {date_label} "
                + ("where everyone is free. " if all_free_required else ". ")
                + "Try a different day or declare availability in My Schedule."
            ),
            "reasoning": [
                f"Scanned 08:00-20:00 in 30-minute steps for '{ev_title}' on {target_date}.",
                "Every candidate slot had at least one conflicting commitment"
                + (" or unconfirmed availability (everyone-free was required)." if all_free_required else "."),
            ],
            "recommendations": [],
        }

    top = recommendations[0]
    slot_list = ", ".join(
        f"{_format_12h(r['action']['startTime'])}-{_format_12h(r['action']['endTime'])}"
        for r in recommendations[:3]
    )
    prompt = (
        f"Found {len(recommendations)} alternative slot(s) for '{ev_title}' on {date_label}: {slot_list}. "
        f"Best option: {_format_12h(top['action']['startTime'])}. Nothing has been changed yet."
    )
    reasoning = [
        f"Identified event '{ev_title}' ({event.get('date')} {_format_12h(event.get('startTime', '00:00'))}-{_format_12h(event.get('endTime', '00:00'))}).",
        f"Evaluated 30-minute candidate slots on {target_date} against calendar events and declared personal schedules for {len(involved_members)} involved member(s).",
        "Slots with any conflict were rejected; Unknown availability is flagged, never assumed free.",
        "Confirmation required before the event is actually rescheduled.",
    ]
    if all_free_required:
        reasoning.append("Restricted to slots where every involved member has explicitly declared availability.")
    if spec.get("explanation"):
        reasoning.insert(0, f"AI interpretation: {spec['explanation']}")
    primary_name = members_by_name(members, event.get("memberId") or "")
    return {
        "engine": _engine_for_spec(spec),
        "intent": "reschedule_options",
        "requiresConfirmation": True,
        "reply": prompt,
        "confirmationPrompt": prompt,
        "recommendedMemberId": event.get("memberId") or (involved_members[0]["id"] if involved_members else None),
        "recommendedMemberName": primary_name or event.get("title"),
        "reasoning": reasoning,
        "recommendations": recommendations,
        "proposedAction": top["action"],
    }


def members_by_name(members: List[Dict[str, Any]], member_id: str) -> Optional[str]:
    for m in members:
        if m.get("id") == member_id:
            return m.get("name")
    return None


def _handle_create_event_spec(
    spec: Dict[str, Any],
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    reference_date: str,
) -> Optional[Dict[str, Any]]:
    """Build a deterministic create_event response from a validated Bedrock spec."""
    member_id = spec.get("memberId")
    if not member_id:
        return None
    member = next((m for m in members if m["id"] == member_id), None)
    if member is None:
        return None
    target_date = spec.get("date") or reference_date
    start_time = spec.get("startTime") or "17:30"
    end_time = spec.get("endTime") or _to_hhmm(_to_minutes(start_time) + 60)
    title = (spec.get("taskTitle") or spec.get("eventTitle") or "Family Event").strip()[:140]
    conflicts = detect_conflicts(
        events,
        member_id,
        target_date,
        start_time,
        end_time,
        personal_schedules=personal_schedules,
    )
    reasoning = [
        f"Extracted event '{title}' for {member.get('name')} on {target_date} at {_format_12h(start_time)}.",
        "No conflicts detected." if not conflicts else conflicts[0]["reason"],
        "Confirmation required before creating the calendar event.",
    ]
    if spec.get("explanation"):
        reasoning.insert(0, f"AI interpretation: {spec['explanation']}")
    return {
        "engine": "google-gemini" if spec.get("_provider") == "gemini" else "amazon-bedrock",
        "intent": "schedule_event",
        "requiresConfirmation": True,
        "reply": f"I extracted '{title}' for {member.get('name')} on {target_date} at {_format_12h(start_time)}.",
        "confirmationPrompt": f"Would you like me to add '{title}' on {target_date} at {_format_12h(start_time)}?",
        "reasoning": reasoning,
        "conflictsDetected": conflicts,
        "proposedAction": {
            "type": "create_event",
            "title": title,
            "memberId": member_id,
            "date": target_date,
            "startTime": start_time,
            "endTime": end_time,
            "recurrence": "none",
            "category": "Family",
        },
    }


def scan_household_for_suggestions(
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    existing_suggestions: List[Dict[str, Any]],
    reference_date: str,
    household_id: str = "",
    horizon_days: int = 14,
    max_results: int = 10,
    groceries: Optional[List[Dict[str, Any]]] = None,
    bills: Optional[List[Dict[str, Any]]] = None,
    notifications: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Proactively detect actionable coordination gaps from real household data.
    Idempotent via dedupeKey; never executes changes; expects viewer-filtered
    events/schedules so private commitments are not leaked into suggestions.
    """
    horizon_end = _add_days_iso(reference_date, horizon_days)
    soon_end = _add_days_iso(reference_date, 3)
    existing_keys = {
        s.get("dedupeKey") for s in (existing_suggestions or []) if s.get("dedupeKey")
    }
    member_by_id = {m["id"]: m for m in members}
    suggestions: List[Dict[str, Any]] = []
    seen: set = set()

    def _emit(kind: str, dedupe: str, **fields: Any) -> None:
        if len(suggestions) >= max_results:
            return
        if dedupe in existing_keys or dedupe in seen:
            return
        seen.add(dedupe)
        priority = fields.pop("priority", "Medium")
        member_id = fields.get("recommendedMemberId") or ""
        member_name = member_by_id.get(member_id, {}).get("name", "a household member")
        suggestions.append(
            {
                "id": f"sug-{uuid.uuid4().hex[:8]}",
                "householdId": household_id or fields.pop("householdId", ""),
                "title": fields.pop("title"),
                "summary": fields.pop("summary"),
                "recommendedMemberId": member_id,
                "recommendedMemberName": member_name,
                "relatedEventId": fields.pop("relatedEventId", None),
                "relatedTaskId": fields.pop("relatedTaskId", None),
                "date": fields.get("date") or reference_date,
                "startTime": fields.get("startTime") or "09:00",
                "endTime": fields.get("endTime") or "10:00",
                "status": "pending",
                "reasoning": fields.pop("reasoning"),
                "createdAt": datetime.now().isoformat(timespec="seconds"),
                "kind": kind,
                "dedupeKey": dedupe,
                "priority": priority,
                "proposedAction": fields.pop("proposedAction", None),
            }
        )

    def _best_available_for(date_str: str, start: str, end: str, exclude_ids: set) -> Optional[Dict[str, Any]]:
        ranked = evaluate_member_availability(
            members,
            events,
            date_str,
            start,
            end,
            require_adult=True,
            travel_buffer_mins=15,
            personal_schedules=personal_schedules,
        )
        for c in ranked:
            if c["available"] and c["member"]["id"] not in exclude_ids:
                return c["member"]
        return None

    def _best_available_day(date_str: str, exclude_ids: set) -> Optional[Dict[str, Any]]:
        for c in _evaluate_day_level(members, events, personal_schedules, date_str):
            if c["available"] and c["member"]["id"] not in exclude_ids:
                return c["member"]
        return None

    # A. Upcoming events needing a driver or assignee within the horizon
    for ev in events:
        d = ev.get("date") or ""
        if not (_is_valid_iso_date(d) and reference_date <= d <= horizon_end):
            continue
        needs_driver = ev.get("status") == "Needs Driver"
        unassigned = not ev.get("assignedToId")
        if not (needs_driver or unassigned):
            continue
        involved = {ev.get("memberId"), ev.get("assignedToId")} - {None, ""}
        best = _best_available_for(d, ev.get("startTime", "09:00"), ev.get("endTime", "10:00"), involved)
        if best is None:
            continue  # not actionable until someone declares availability
        ev_title = ev.get("title", "Household event")
        _emit(
            "event_assignee",
            f"event_assignee:{ev['id']}",
            householdId=ev.get("householdId", ""),
            title=f"Assign someone for '{ev_title}'",
            summary=(
                f"'{ev_title}' on {d} has no confirmed assignee"
                + (" and is marked 'Needs Driver'." if needs_driver else ".")
            ),
            recommendedMemberId=best["id"],
            relatedEventId=ev["id"],
            date=d,
            startTime=ev.get("startTime", "09:00"),
            endTime=ev.get("endTime", "10:00"),
            priority="High" if d <= soon_end else "Medium",
            reasoning=[
                f"Event '{ev_title}' on {d} requires an assigned member"
                + (" (status: Needs Driver)." if needs_driver else "."),
                f"{best.get('name')} is the highest-ranked adult with confirmed availability and zero conflicts for that slot.",
                "Confirmation required before the assignment is saved.",
            ],
            proposedAction={
                "type": "assign_responsibility",
                "title": f"Cover '{ev_title}'",
                "assignedToId": best["id"],
                "date": d,
                "startTime": ev.get("startTime"),
                "endTime": ev.get("endTime"),
                "priority": "High",
            },
        )

    # B. Unassigned tasks approaching deadlines (next 7 days)
    unassigned_deadline = _add_days_iso(reference_date, 7)
    for t in tasks:
        if t.get("status") == "Completed":
            continue
        if t.get("assignedToId"):
            continue
        due = t.get("dueDate") or ""
        if not (_is_valid_iso_date(due) and reference_date <= due <= unassigned_deadline):
            continue
        best = _best_available_day(due, set())
        if best is None:
            continue
        _emit(
            "task_unassigned",
            f"task_unassigned:{t['id']}",
            householdId=t.get("householdId", ""),
            title=f"Assign '{t.get('title', 'task')}'",
            summary=f"Task '{t.get('title')}' is due {due} with no assignee.",
            recommendedMemberId=best["id"],
            relatedTaskId=t["id"],
            date=due,
            priority="High" if due <= soon_end else "Medium",
            reasoning=[
                f"Task '{t.get('title')}' is unassigned and due on {due}.",
                f"{best.get('name')} ranked highest for availability on that date.",
                "Confirmation required before the task is assigned.",
            ],
            proposedAction={
                "type": "create_task",
                "title": t.get("title", "Task"),
                "assignedToId": best["id"],
                "dueDate": due,
                "priority": t.get("priority", "Medium"),
                "category": t.get("category", "Household"),
            },
        )

    # C. Overdue pending tasks -> suggest reassignment/follow-up
    for t in tasks:
        if t.get("status") == "Completed":
            continue
        due = t.get("dueDate") or ""
        if not (_is_valid_iso_date(due) and due < reference_date):
            continue
        best = _best_available_day(reference_date, set())
        if best is None:
            continue
        _emit(
            "task_overdue",
            f"task_overdue:{t['id']}",
            householdId=t.get("householdId", ""),
            title=f"Follow up on overdue '{t.get('title', 'task')}'",
            summary=f"Task '{t.get('title')}' was due {due} and is still pending.",
            recommendedMemberId=best["id"],
            relatedTaskId=t["id"],
            date=reference_date,
            priority="High",
            reasoning=[
                f"Task '{t.get('title')}' is overdue (due {due}).",
                f"{best.get('name')} is available today to take it over or confirm completion.",
                "Confirmation required before reassignment.",
            ],
            proposedAction={
                "type": "assign_responsibility",
                "title": f"Complete '{t.get('title', 'task')}'",
                "assignedToId": best["id"],
                "date": reference_date,
                "priority": "High",
            },
        )

    # D. Scheduling conflicts on upcoming events
    for ev in events:
        d = ev.get("date") or ""
        if not (_is_valid_iso_date(d) and reference_date <= d <= horizon_end):
            continue
        for mid in {ev.get("memberId"), ev.get("assignedToId")} - {None, ""}:
            conf = detect_conflicts(
                events,
                mid,
                d,
                ev.get("startTime", "09:00"),
                ev.get("endTime", "10:00"),
                travel_buffer_mins=15,
                personal_schedules=personal_schedules,
                exclude_event_id=ev["id"],
            )
            if not conf:
                continue
            m = member_by_id.get(mid, {})
            _emit(
                "schedule_conflict",
                f"conflict:{ev['id']}:{mid}",
                householdId=ev.get("householdId", ""),
                title=f"Resolve conflict for '{ev.get('title', 'event')}'",
                summary=(
                    f"{m.get('name', 'A member')} has overlapping commitments around "
                    f"'{ev.get('title')}' on {d}."
                ),
                recommendedMemberId=mid,
                relatedEventId=ev["id"],
                date=d,
                startTime=ev.get("startTime", "09:00"),
                endTime=ev.get("endTime", "10:00"),
                priority="High" if d <= soon_end else "Medium",
                reasoning=[
                    f"'{ev.get('title')}' on {d} overlaps with: " + "; ".join(c.get("reason", "conflict") for c in conf[:2]),
                    "Review the event or find an alternative slot before it causes a missed commitment.",
                    "Confirmation required before rescheduling.",
                ],
                proposedAction={
                    "type": "reschedule_event",
                    "eventId": ev["id"],
                    "title": ev.get("title", "Event"),
                    "memberId": ev.get("memberId"),
                    "assignedToId": ev.get("assignedToId"),
                    "date": d,
                    "startTime": ev.get("startTime"),
                    "endTime": ev.get("endTime"),
                },
            )

    # E. Extended Tara 4.0 proactive detections (imbalance, prep gaps, groceries, bills, unconfirmed, recurring)
    extend_proactive_suggestions(
        _emit,
        members,
        events,
        tasks,
        personal_schedules,
        groceries or [],
        bills or [],
        notifications or [],
        reference_date,
        horizon_end,
        existing_keys,
    )

    return suggestions


def _attach_tara_metadata(
    result: Dict[str, Any],
    viewer: Optional[Dict[str, Any]],
    members: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Ensure every coordinator response has consistent Tara expression and follow-up chips."""
    out = dict(result)
    intent = str(out.get("intent") or "")
    conflicts = out.get("conflictsDetected") or []
    if not out.get("taraExpression"):
        if conflicts or intent == "conflict_alert":
            out["taraExpression"] = "concerned"
        elif intent in ("availability_unknown", "clarification_needed", "memory_confirm"):
            out["taraExpression"] = "curious"
        elif intent == "memory_save":
            out["taraExpression"] = "celebrating"
        else:
            out["taraExpression"] = "happy"

    if not out.get("followUpSuggestions"):
        if out.get("requiresConfirmation"):
            out["followUpSuggestions"] = [
                "What should I focus on today?",
                "Who has the most responsibilities this week?",
            ]
        elif intent == "availability_unknown":
            out["followUpSuggestions"] = [
                "Who has the least workload this week?",
                "What does everyone have planned this weekend?",
            ]
        else:
            out["followUpSuggestions"] = [
                "What should I focus on today?",
                "Help us organise a birthday party this weekend",
            ]
    return out


def coordinate_natural_language(
    instruction: str,
    household_state: Dict[str, Any],
    reference_date: str,
    config: Any = None,
    *,
    viewer: Optional[Dict[str, Any]] = None,
    conversation_context: Optional[Dict[str, Any]] = None,
    user_memories: Optional[List[Dict[str, Any]]] = None,
    household_memories: Optional[List[Dict[str, Any]]] = None,
    structured_context: Optional[Dict[str, Any]] = None,
    repo: Any = None,
    user_key: str = "",
    household_id: str = "",
    can_manage_household_memory: bool = True,
) -> Dict[str, Any]:
    """
    Process natural-language household instruction into a structured, confirmation-gated recommendation.
    Uses Gemini / Bedrock NLU when configured, backed by authoritative deterministic backend logic.
    """
    members: List[Dict[str, Any]] = household_state.get("members", [])
    events: List[Dict[str, Any]] = household_state.get("events", [])
    personal_schedules: List[Dict[str, Any]] = household_state.get("personalSchedules", [])
    tasks: List[Dict[str, Any]] = household_state.get("tasks", [])
    groceries: List[Dict[str, Any]] = household_state.get("groceries", [])
    bills: List[Dict[str, Any]] = household_state.get("bills", [])
    active_viewer = viewer or (members[0] if members else {"id": "", "name": "Member", "role": "Member"})
    nick = _member_preferred_nickname(active_viewer)
    conv_turns = (conversation_context or {}).get("recentTurns") or []

    # 0. Guard against embedded prompt injection attempts
    if detect_prompt_injection(instruction):
        return _attach_tara_metadata(
            {
                "engine": "deterministic-nlp-fallback",
                "intent": "general_question",
                "requiresConfirmation": False,
                "taraExpression": "concerned",
                "reply": (
                    f"Nice try, {nick} — I stick strictly to your household's permissions and never bypass access rules. "
                    "Ask me about your visible schedules, tasks, groceries, or plans instead!"
                ),
                "reasoning": ["Prompt-injection pattern ignored; server-side permissions remain authoritative."],
            },
            active_viewer,
            members,
        )

    # 0b. Explicit memory commands (remember / forget / review)
    mem_reply = handle_memory_turn(
        instruction,
        active_viewer,
        user_key,
        household_id or (household_state.get("household") or {}).get("id", ""),
        user_memories or [],
        household_memories or [],
        conv_turns,
        repo=repo,
        can_manage_household_memory=can_manage_household_memory,
    )
    if mem_reply is not None:
        return _attach_tara_metadata(mem_reply, active_viewer, members)

    # 0c. Multi-turn follow-up resolution ("Next Saturday.", "Yes, and remind me about the cake.", "Move it to Sunday.")
    followup_res = resolve_conversational_followup(
        instruction,
        conversation_context,
        members,
        events,
        tasks,
        personal_schedules,
        groceries,
        reference_date,
        active_viewer,
    )
    forced_reschedule_spec: Optional[Dict[str, Any]] = None
    if followup_res is not None:
        if "_resolvedSpec" in followup_res:
            forced_reschedule_spec = followup_res["_resolvedSpec"]
        else:
            return _attach_tara_metadata(followup_res, active_viewer, members)

    lower = instruction.lower()
    target_date, date_label = _resolve_date_from_text(instruction, reference_date)
    is_assignment_q = _assignment_question(lower)

    if forced_reschedule_spec is not None:
        res_out = _handle_reschedule_request(
            instruction,
            lower,
            members,
            events,
            personal_schedules,
            reference_date,
            forced_reschedule_spec,
        )
        return _attach_tara_metadata(res_out, active_viewer, members)

    # 0d. Empty household safeguard when household has no members
    if not members:
        return _attach_tara_metadata(
            {
                "engine": "deterministic-nlp-fallback",
                "intent": "general_question",
                "requiresConfirmation": False,
                "taraExpression": "curious",
                "reply": "Your household doesn't have any members configured yet. Add members in Family or join a household first.",
                "reasoning": ["Checked household roster: 0 members available."],
            },
            active_viewer,
            members,
        )

    # 0e. Daily personal focus ("What should I focus on today?")
    if any(
        phrase in lower
        for phrase in (
            "focus on today",
            "should i focus",
            "my focus today",
            "my day looking",
            "prioritise today",
            "prioritize today",
            "what do i have today",
        )
    ):
        return _attach_tara_metadata(
            handle_daily_focus_turn(
                active_viewer,
                members,
                tasks,
                events,
                personal_schedules,
                bills,
                groceries,
                reference_date,
                detect_conflicts,
            ),
            active_viewer,
            members,
        )

    # 0f. Explicit workload imbalance / most responsibilities comparison
    if any(
        phrase in lower
        for phrase in (
            "most responsibilities",
            "who is overloaded",
            "anyone overloaded",
            "compare workload",
            "workload imbalance",
            "who has the most",
        )
    ):
        return _attach_tara_metadata(
            handle_workload_comparison_turn(
                instruction,
                active_viewer,
                members,
                tasks,
                events,
                personal_schedules,
                reference_date,
                has_declared_availability,
            ),
            active_viewer,
            members,
        )

    # 0g. Explicit grocery add via chat ("Add milk and bread to groceries")
    if ("grocery" in lower or "groceries" in lower or "shopping list" in lower) and any(
        lower.startswith(prefix) for prefix in ("add ", "put ", "buy ", "need ")
    ) and not is_assignment_q:
        raw_list = re.sub(r"^(add|put|buy|need)\s+", "", instruction.strip(), flags=re.IGNORECASE)
        raw_list = re.sub(r"\s+(to|on|in)\s+(the\s+)?(shared\s+)?(groceries|grocery list|shopping list).*$", "", raw_list, flags=re.IGNORECASE)
        items = [x.strip(" .") for x in re.split(r",|\band\b", raw_list) if x.strip(" .")]
        if items:
            return _attach_tara_metadata(
                {
                    "engine": "deterministic-nlp-fallback",
                    "intent": "add_groceries",
                    "requiresConfirmation": True,
                    "taraExpression": "happy",
                    "reply": f"Sure thing, {nick}! Want me to add {', '.join(items[:6])} to your shared grocery list?",
                    "confirmationPrompt": f"Add {len(items[:6])} grocery item(s) to your household list?",
                    "reasoning": ["Parsed grocery items from your request; confirmation required before adding to shared groceries."],
                    "proposedAction": {
                        "type": "add_groceries",
                        "title": f"Add groceries: {', '.join(items[:4])}",
                        "groceries": items[:8],
                    },
                },
                active_viewer,
                members,
            )

    llm_summary: Dict[str, Any] = (
        build_bounded_llm_payload(structured_context)
        if structured_context is not None
        else {
            "referenceDate": reference_date,
            "members": [
                {"name": _member_preferred_nickname(member), "role": member.get("role", "Member")}
                for member in members[:12]
            ],
            "upcomingEvents": [
                {
                    "title": sanitize_untrusted_text(event.get("title", ""), 80),
                    "date": event.get("date"),
                    "startTime": event.get("startTime"),
                    "endTime": event.get("endTime"),
                }
                for event in events[:12]
            ],
        }
    )

    # LLM NLU extracts intent only; deterministic logic evaluates and proposes.
    llm_spec = _call_llm_if_configured(
        sanitize_untrusted_text(instruction, 1000),
        llm_summary,
        config,
        members,
        events,
        reference_date,
    )
    if llm_spec:
        spec_intent = llm_spec.get("intent")
        # Keep household errands and shopping responsibilities on the task path
        # even if an LLM labels them as calendar events.
        if spec_intent == "create_event" and (
            _assignment_question(lower)
            or any(token in lower for token in ("grocery shopping", "groceries", "shopping", "errand", "chore", "handle the"))
        ):
            llm_spec = {**llm_spec, "intent": "assign_task"}
            spec_intent = "assign_task"
        if spec_intent == "assign_task" or spec_intent == "availability_query":
            return _attach_tara_metadata(
                _handle_assignment_request(
                    instruction, lower, members, events, personal_schedules, reference_date, llm_spec, tasks=tasks
                ),
                active_viewer,
                members,
            )
        if spec_intent == "workload_comparison":
            out = handle_workload_comparison_turn(
                instruction, active_viewer, members, tasks, events, personal_schedules, reference_date, has_declared_availability
            )
            out["engine"] = "google-gemini" if llm_spec.get("_provider") == "gemini" else out["engine"]
            return _attach_tara_metadata(out, active_viewer, members)
        if spec_intent == "daily_focus":
            out = handle_daily_focus_turn(
                active_viewer, members, tasks, events, personal_schedules, bills, groceries, reference_date, detect_conflicts
            )
            out["engine"] = "google-gemini" if llm_spec.get("_provider") == "gemini" else out["engine"]
            return _attach_tara_metadata(out, active_viewer, members)
        if spec_intent == "reschedule_event":
            return _attach_tara_metadata(
                _handle_reschedule_request(
                    instruction, lower, members, events, personal_schedules, reference_date, llm_spec
                ),
                active_viewer,
                members,
            )
        if spec_intent == "create_event":
            created = _handle_create_event_spec(
                llm_spec, members, events, personal_schedules, reference_date
            )
            if created is not None:
                return _attach_tara_metadata(created, active_viewer, members)
        # bill_lookup / schedule_summary / general_question / invalid specs
        # fall through to deterministic handling below.

    # 1. Bill query detection
    if not is_assignment_q and (
        "bill" in lower or "electricity" in lower or "due" in lower
    ):
        matching = [
            b for b in bills if any(k in b["title"].lower() or k in b["category"].lower() for k in ["electricity", "water", "internet", "gas", "bill"])
        ]
        if "electricity" in lower:
            elec = [b for b in bills if "electricity" in b["title"].lower() or "electricity" in b["category"].lower()]
            if elec:
                matching = elec
        if matching:
            b = matching[0]
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "bill_lookup",
                "requiresConfirmation": False,
                "reply": f"Your {b['title']} of ₹{b['amount']:,.0f} is due on {b['dueDate']} (Status: {b['status']}).",
                "reasoning": [
                    f"Matched bill record '{b['title']}' in household Bills & Documents.",
                    f"Due date is {b['dueDate']} with reminder rule active.",
                ],
                "confirmationPrompt": f"Would you like to set an extra payment reminder or mark {b['title']} as paid?",
                "proposedAction": {
                    "type": "create_task",
                    "title": f"Pay {b['title']} (₹{b['amount']:,.0f})",
                    "dueDate": b["dueDate"],
                    "priority": "High",
                    "category": "Bills",
                },
            }

    # 2. Festive / gathering planning detection
    if not is_assignment_q and any(w in lower for w in ["diwali", "lohri", "christmas", "eid", "party", "gathering", "guests"]):
        guest_match = re.search(r"(\d+)\s*guests?", lower)
        guests = int(guest_match.group(1)) if guest_match else 15
        festival = "Diwali" if "diwali" in lower else "Lohri" if "lohri" in lower else "Christmas" if "christmas" in lower else "Eid" if "eid" in lower else "Family Gathering"
        ranked = evaluate_member_availability(
            members,
            events,
            target_date,
            "18:00",
            "20:00",
            require_adult=True,
            travel_buffer_mins=0,
            personal_schedules=personal_schedules,
        )
        available_ranked = [c for c in ranked if c["available"]]
        if not available_ranked:
            busy_names = [c["member"]["name"] for c in ranked if c["availabilityState"] == "Busy"]
            unknown_names = [c["member"]["name"] for c in ranked if c["availabilityState"] == "Unknown"]
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "availability_unknown",
                "requiresConfirmation": False,
                "reply": (
                    f"I cannot assign {festival} gathering tasks on {target_date} yet because no adult has "
                    "confirmed availability for that time. Please update 'My Schedule' with available hours first."
                ),
                "reasoning": [
                    f"Checked adult personal schedules and household events on {target_date} (6:00 PM - 8:00 PM).",
                    *(
                        [f"Busy: {', '.join(busy_names)}."] if busy_names else []
                    ),
                    *(
                        [f"Unknown availability (never assumed free): {', '.join(unknown_names)}."]
                        if unknown_names
                        else []
                    ),
                ],
            }

        lead_member = available_ranked[0]["member"]
        second_member = available_ranked[1]["member"] if len(available_ranked) > 1 else lead_member

        tasks = [
            {"title": f"Buy {festival} sweets & dry fruits for {guests} guests", "suggestedAssigneeId": lead_member["id"], "suggestedAssigneeName": lead_member["name"], "category": "Shopping"},
            {"title": "Buy festive groceries & fresh ingredients", "suggestedAssigneeId": second_member["id"], "suggestedAssigneeName": second_member["name"], "category": "Groceries"},
            {"title": "Clean & prepare guest rooms", "suggestedAssigneeId": lead_member["id"], "suggestedAssigneeName": lead_member["name"], "category": "Home"},
            {"title": "Prepare diyas, lights & entrance decorations", "suggestedAssigneeId": second_member["id"], "suggestedAssigneeName": second_member["name"], "category": "Decor"},
            {"title": f"Plan festive menu for {guests} guests", "suggestedAssigneeId": lead_member["id"], "suggestedAssigneeName": lead_member["name"], "category": "Hosting"},
            {"title": "Arrange living room seating & dining setup", "suggestedAssigneeId": second_member["id"], "suggestedAssigneeName": second_member["name"], "category": "Hosting"},
        ]
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "festive_plan",
            "requiresConfirmation": True,
            "reply": f"I've drafted a {festival} gathering plan for {guests} guests on {target_date}, assigning tasks only to members with confirmed availability.",
            "confirmationPrompt": f"Would you like to create the {festival} event plan for {guests} guests and propose these {len(tasks)} assignments?",
            "reasoning": [
                f"Extracted celebration '{festival}' with {guests} expected guests on {target_date}.",
                f"Checked personal schedules & household events on {target_date}: {lead_member['name']} confirmed available ({available_ranked[0]['dayLoadCount']} scheduled items).",
                "Skipped any family members whose availability is Busy or Unknown.",
                "Confirmation required before assigning responsibilities to family members.",
            ],
            "proposedAction": {
                "type": "create_festive_plan",
                "title": f"{festival} Gathering",
                "occasion": festival,
                "date": target_date,
                "guests": guests,
                "tasks": tasks,
                "groceries": ["Fresh milk (4L)", "Paneer & Khoya", "Mixed dry fruits", "Festive sweets box", "Marigold flowers & diyas"],
            },
        }

    # 3. Recurring event creation ("Add swimming class every Tuesday at 5:30 PM")
    if "every " in lower or lower.startswith("add "):
        time_match = re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", lower)
        start_time = _parse_time_token(time_match.group(1)) if time_match else "17:30"
        end_time = _to_hhmm(_to_minutes(start_time) + 60)
        beneficiary = next((m for m in members if m["name"].lower() in lower), members[0])
        title = re.sub(r"^(add|schedule|create)\s+", "", instruction, flags=re.IGNORECASE).strip()
        title = re.sub(r"\s+(every|at|on)\s+.*$", "", title, flags=re.IGNORECASE).strip().title() or "Family Activity"
        conflicts = detect_conflicts(
            events,
            beneficiary["id"],
            target_date,
            start_time,
            end_time,
            personal_schedules=personal_schedules,
        )
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "schedule_event",
            "requiresConfirmation": True,
            "reply": f"I extracted '{title}' for {beneficiary['name']} at {_format_12h(start_time)} ({'Recurring Weekly' if 'every' in lower else date_label}).",
            "confirmationPrompt": f"Would you like me to add '{title}' on {target_date} at {_format_12h(start_time)}?",
            "reasoning": [
                f"Detected member '{beneficiary['name']}' and start time {_format_12h(start_time)} (1 hr duration).",
                "No conflicts detected across calendar events or personal schedules." if not conflicts else conflicts[0]["reason"],
            ],
            "conflictsDetected": conflicts,
            "proposedAction": {
                "type": "create_event",
                "title": title,
                "memberId": beneficiary["id"],
                "date": target_date,
                "startTime": start_time,
                "endTime": end_time,
                "recurrence": "weekly" if "every" in lower else "none",
                "category": "Class" if "class" in lower or "swimming" in lower else "Family",
            },
        }

    # 3b. Reschedule requests ("find another time", "move this event", "alternative slots")
    if any(
        k in lower
        for k in (
            "another time",
            "reschedule",
            "move this",
            "move the",
            "different time",
            "alternative slot",
            "alternative time",
            "find another",
            "find a time for",
            "when everyone is free",
            "everyone is free",
            "everyone free",
        )
    ):
        return _handle_reschedule_request(
            instruction, lower, members, events, personal_schedules, reference_date
        )

    # 3c. Generic task assignment / workload questions
    if is_assignment_q:
        return _handle_assignment_request(
            instruction, lower, members, events, personal_schedules, reference_date
        )

    # 4. Weekend summary ("What does everyone have planned this weekend?")
    if "weekend" in lower or "planned" in lower:
        base = datetime.strptime(reference_date, "%Y-%m-%d")
        sat = base + timedelta(days=(5 - base.weekday()) % 7)
        sun = sat + timedelta(days=1)
        wk_dates = [sat.strftime("%Y-%m-%d"), sun.strftime("%Y-%m-%d")]
        wk_events = [
            e
            for e in events
            if any(get_intervals_on_date(e, d, is_personal_schedule=False) for d in wk_dates)
        ]
        wk_sched_count = sum(
            1
            for s in personal_schedules
            if s.get("entryType", "busy") != "available"
            and any(get_intervals_on_date(s, d, is_personal_schedule=True) for d in wk_dates)
        )
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "schedule_summary",
            "requiresConfirmation": False,
            "reply": (
                f"There are {len(wk_events)} household events and {wk_sched_count} personal schedule commitments this weekend ({sat.strftime('%b %d')}–{sun.strftime('%b %d')}): "
                + (", ".join(f"{e['title']} ({e['date']} at {_format_12h(e['startTime'])})" for e in wk_events[:4]) or "no shared household events listed.")
            ),
            "reasoning": [
                f"Scanned household calendar & recurring personal schedules for {wk_dates[0]} and {wk_dates[1]}.",
                "Respected member schedule visibility settings.",
            ],
        }

    # 5. Core Coordination / Pickup / Drop-off / Conflict Resolution
    time_matches = re.findall(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", lower)
    target_start = "17:30"
    if time_matches:
        # Pick the activity time if multiple times mentioned (e.g., "work until 8 PM ... swimming at 5:30 PM")
        target_start = _parse_time_token(time_matches[1] if len(time_matches) > 1 else time_matches[0]) or "17:30"
    elif "5:30" in lower:
        target_start = "17:30"
    elif "pick up" in lower or "pickup" in lower:
        target_start = "18:30"
    target_end = _to_hhmm(_to_minutes(target_start) + 45)

    # Identify beneficiary (child or mentioned member)
    children = [m for m in members if m.get("role") == "Child"]
    beneficiary = next((m for m in children if m["name"].lower() in lower), children[0] if children else members[0])

    # Identify any explicitly busy/free mentions in the prompt text itself
    explicit_busy = set()
    explicit_free = set()
    for m in members:
        m_low = m["name"].lower()
        if m_low in lower:
            if any(k in lower for k in [f"{m_low} has work", f"{m_low} is working", f"{m_low} is busy", f"{m_low} in a meeting"]):
                explicit_busy.add(m["id"])
            if any(k in lower for k in [f"{m_low} is free", f"{m_low} is available"]):
                explicit_free.add(m["id"])

    ranked = evaluate_member_availability(
        members,
        events,
        target_date,
        target_start,
        target_end,
        require_adult=True,
        travel_buffer_mins=15,
        personal_schedules=personal_schedules,
    )

    # Adjust with explicit prompt statements without overriding real schedule conflicts
    for item in ranked:
        mid = item["member"]["id"]
        if mid in explicit_busy:
            item["availabilityState"] = "Busy"
            item["available"] = False
            item["score"] -= 200
            item["conflicts"].append({"reason": f"{item['member']['name']} was noted as working/busy in your message."})
        elif mid in explicit_free and not item["conflicts"]:
            item["availabilityState"] = "Available"
            item["available"] = True
            item["score"] += 150

    ranked.sort(key=lambda c: c["score"], reverse=True)
    best = next((c for c in ranked if c["available"]), None)
    busy_names = [c["member"]["name"] for c in ranked if c["availabilityState"] == "Busy"]
    unknown_names = [c["member"]["name"] for c in ranked if c["availabilityState"] == "Unknown"]

    activity = "swimming" if "swimming" in lower else "pick up" if ("pick up" in lower or "pickup" in lower) else "activity"
    if best and best["available"]:
        best_name = best["member"]["name"]
        excluded_parts = []
        if busy_names:
            excluded_parts.append(f"{', '.join(busy_names)} {'has a conflict' if len(busy_names) == 1 else 'have conflicts'}")
        if unknown_names:
            excluded_parts.append(f"{', '.join(unknown_names)} {'has unknown availability' if len(unknown_names) == 1 else 'have unknown availability'}")
        status_note = f", while {' and '.join(excluded_parts)}" if excluded_parts else ""
        prompt_text = (
            f"Would you like to assign {best_name} to take {beneficiary['name']} to {activity} "
            f"({date_label} at {_format_12h(target_start)})? {best_name} has confirmed availability{status_note}."
        )
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "coordinate_assignment",
            "requiresConfirmation": True,
            "reply": prompt_text,
            "confirmationPrompt": prompt_text,
            "recommendedMemberId": best["member"]["id"],
            "recommendedMemberName": best_name,
            "reasoning": [
                f"Checked personal schedules & household calendar events on {target_date} around {_format_12h(target_start)} (with 15m travel buffer).",
                f"{best_name} has confirmed availability with zero overlapping commitments ({best['member']['role']}).",
                *(
                    [f"Excluded {', '.join(busy_names)} due to overlapping work/schedule commitments."]
                    if busy_names
                    else []
                ),
                *(
                    [f"Did not consider {', '.join(unknown_names)} because their availability is Unknown."]
                    if unknown_names
                    else []
                ),
                "Confirmation required: GharWise never assumes availability means consent.",
            ],
            "proposedAction": {
                "type": "assign_responsibility",
                "title": f"Take {beneficiary['name']} to {activity}" if activity != "pick up" else f"Pick up {beneficiary['name']}",
                "assignedToId": best["member"]["id"],
                "beneficiaryId": beneficiary["id"],
                "date": target_date,
                "startTime": target_start,
                "endTime": target_end,
                "priority": "High",
            },
        }

    if unknown_names:
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "availability_unknown",
            "requiresConfirmation": False,
            "reply": (
                f"I cannot assign anyone for {beneficiary['name']}'s {activity} on {target_date} at {_format_12h(target_start)} "
                "because no eligible adult has confirmed availability. "
                + (f"Busy: {', '.join(busy_names)}. " if busy_names else "")
                + f"Unknown availability: {', '.join(unknown_names)} — ask them to declare availability in My Schedule."
            ),
            "reasoning": [
                f"Checked personal schedules & household calendar events on {target_date} at {_format_12h(target_start)} with 15m travel buffer.",
                *(
                    [f"Busy (conflict detected): {', '.join(busy_names)}."] if busy_names else []
                ),
                f"Unknown (no declared availability — never assumed free): {', '.join(unknown_names)}.",
                "GharWise never assigns tasks when availability is unknown.",
            ],
        }

    return {
        "engine": "deterministic-nlp-fallback",
        "intent": "conflict_alert",
        "requiresConfirmation": False,
        "reply": f"Everyone eligible appears busy around {_format_12h(target_start)} on {target_date}. Would you like to reschedule or request a flexible swap?",
        "reasoning": [
            f"Checked all adult personal schedules and household events on {target_date} at {_format_12h(target_start)} with 15m travel buffer.",
            "Every eligible adult had an overlapping commitment.",
        ],
    }
