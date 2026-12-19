"""AI Family Coordinator: Amazon Bedrock integration + deterministic schedule validation & conflict engine."""

import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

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
    if "sunday" in lower:
        days_ahead = (6 - base.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        d = base + timedelta(days=days_ahead)
        return d.strftime("%Y-%m-%d"), "Sunday"
    if "tuesday" in lower:
        days_ahead = (1 - base.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        d = base + timedelta(days=days_ahead)
        return d.strftime("%Y-%m-%d"), "every Tuesday"
    return reference_date, "today"


def _call_bedrock_if_configured(
    prompt: str, context_summary: Dict[str, Any], config: Any
) -> Optional[Dict[str, Any]]:
    """Invoke Amazon Bedrock Converse API only when explicitly configured."""
    if not getattr(config, "is_bedrock_configured", False):
        return None
    try:
        import boto3  # type: ignore

        client = boto3.client("bedrock-runtime", region_name=config.aws_region)
        system_prompt = (
            "You are the GharWise AI Family Coordinator. Extract people, dates, times, locations, "
            "and responsibilities from the user's household instruction. Return ONLY valid JSON with keys: "
            "intent, summary, confirmationPrompt, reasoning, requiresConfirmation (always true), "
            "proposedEvent (optional), proposedTask (optional), proposedFestivePlan (optional). "
            "Never assume someone is willing just because they are free."
        )
        response = client.converse(
            modelId=config.bedrock_model_id,
            system=[{"text": system_prompt}],
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "text": json.dumps(
                                {"instruction": prompt, "householdContext": context_summary}
                            )
                        }
                    ],
                }
            ],
            inferenceConfig={"temperature": 0.2, "maxTokens": 900},
        )
        text = response["output"]["message"]["content"][0]["text"]
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            parsed["requiresConfirmation"] = True
            parsed["engine"] = "amazon-bedrock"
            return parsed
    except Exception:
        return None
    return None


def coordinate_natural_language(
    instruction: str,
    household_state: Dict[str, Any],
    reference_date: str,
    config: Any = None,
) -> Dict[str, Any]:
    """
    Process natural-language household instruction into a structured, confirmation-gated recommendation.
    Uses Amazon Bedrock when configured, validated by deterministic backend scheduling logic.
    """
    members: List[Dict[str, Any]] = household_state.get("members", [])
    events: List[Dict[str, Any]] = household_state.get("events", [])
    personal_schedules: List[Dict[str, Any]] = household_state.get("personalSchedules", [])
    bills: List[Dict[str, Any]] = household_state.get("bills", [])

    bedrock_result = _call_bedrock_if_configured(
        instruction,
        {
            "referenceDate": reference_date,
            "members": [
                {"id": m["id"], "name": m["name"], "role": m["role"]} for m in members
            ],
            "eventsOnDate": [
                e for e in events if get_intervals_on_date(e, reference_date, is_personal_schedule=False)
            ],
            "personalSchedulesSummary": [
                {
                    "memberId": s.get("memberId"),
                    "entryType": s.get("entryType", "busy"),
                    "startTime": s.get("startTime"),
                    "endTime": s.get("endTime"),
                    "category": s.get("category"),
                    "title": (
                        "Private schedule"
                        if s.get("visibility") in ("private", "busy_only")
                        else s.get("title")
                    ),
                }
                for s in personal_schedules
                if get_intervals_on_date(s, reference_date, is_personal_schedule=True)
            ],
        },
        config,
    )
    if bedrock_result:
        return bedrock_result

    lower = instruction.lower()
    target_date, date_label = _resolve_date_from_text(instruction, reference_date)

    # 1. Bill query detection
    if "bill" in lower or "electricity" in lower or "due" in lower:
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
    if any(w in lower for w in ["diwali", "lohri", "christmas", "eid", "party", "gathering", "guests"]):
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
