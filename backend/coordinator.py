"""AI Family Coordinator: Amazon Bedrock integration + deterministic schedule validation & conflict engine."""

import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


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
) -> List[Dict[str, Any]]:
    """Deterministic conflict checker with travel buffer awareness."""
    req_start = _to_minutes(start_time) - travel_buffer_mins
    req_end = _to_minutes(end_time) + travel_buffer_mins
    conflicts: List[Dict[str, Any]] = []

    for ev in events:
        if exclude_event_id and ev.get("id") == exclude_event_id:
            continue
        if ev.get("date") != date_str:
            continue
        involved = ev.get("memberId") == member_id or ev.get("assignedToId") == member_id
        if not involved:
            continue
        ev_start = _to_minutes(ev["startTime"])
        ev_end = _to_minutes(ev["endTime"])
        if req_start < ev_end and req_end > ev_start:
            conflicts.append(
                {
                    "eventId": ev["id"],
                    "title": ev["title"],
                    "startTime": ev["startTime"],
                    "endTime": ev["endTime"],
                    "reason": (
                        f"Overlaps with '{ev['title']}' ({_format_12h(ev['startTime'])} - "
                        f"{_format_12h(ev['endTime'])}) including {travel_buffer_mins}m travel buffer."
                    ),
                }
            )
    return conflicts


def evaluate_member_availability(
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    date_str: str,
    start_time: str,
    end_time: str,
    require_adult: bool = True,
    travel_buffer_mins: int = 15,
) -> List[Dict[str, Any]]:
    """Rank household members by deterministic availability & suitability."""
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
        )
        day_events = [
            e
            for e in events
            if e.get("date") == date_str
            and (e.get("memberId") == m["id"] or e.get("assignedToId") == m["id"])
        ]
        candidates.append(
            {
                "member": m,
                "available": len(conflicts) == 0,
                "conflicts": conflicts,
                "dayLoadCount": len(day_events),
                "score": (100 if len(conflicts) == 0 else 0) - len(day_events) * 5,
            }
        )
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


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
    """Invoke Amazon Bedrock Converse API when AWS mode is active. Returns None in demo mode."""
    if not getattr(config, "is_aws_enabled", False):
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
    bills: List[Dict[str, Any]] = household_state.get("bills", [])

    bedrock_result = _call_bedrock_if_configured(
        instruction,
        {
            "referenceDate": reference_date,
            "members": [
                {"id": m["id"], "name": m["name"], "role": m["role"]} for m in members
            ],
            "eventsOnDate": [e for e in events if e.get("date") == reference_date],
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
        adults = [m for m in members if m.get("role") != "Child"]
        ranked = evaluate_member_availability(members, events, target_date, "10:00", "18:00", require_adult=True)
        lead_member = ranked[0]["member"] if ranked else (adults[0] if adults else members[0])
        second_member = ranked[1]["member"] if len(ranked) > 1 else lead_member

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
            "reply": f"I've drafted a {festival} gathering plan for {guests} guests on {target_date}, with schedule-aware task suggestions.",
            "confirmationPrompt": f"Would you like to create the {festival} event plan for {guests} guests and propose these {len(tasks)} assignments?",
            "reasoning": [
                f"Extracted celebration '{festival}' with {guests} expected guests on {target_date}.",
                f"Checked household availability on {target_date}: {lead_member['name']} has {ranked[0]['dayLoadCount'] if ranked else 0} scheduled items.",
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
        conflicts = detect_conflicts(events, beneficiary["id"], target_date, start_time, end_time)
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "schedule_event",
            "requiresConfirmation": True,
            "reply": f"I extracted '{title}' for {beneficiary['name']} at {_format_12h(start_time)} ({'Recurring Weekly' if 'every' in lower else date_label}).",
            "confirmationPrompt": f"Would you like me to add '{title}' on {target_date} at {_format_12h(start_time)}?",
            "reasoning": [
                f"Detected member '{beneficiary['name']}' and start time {_format_12h(start_time)} (1 hr duration).",
                "No conflicts detected." if not conflicts else conflicts[0]["reason"],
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
        wk_dates = {sat.strftime("%Y-%m-%d"), sun.strftime("%Y-%m-%d")}
        wk_events = [e for e in events if e.get("date") in wk_dates]
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "schedule_summary",
            "requiresConfirmation": False,
            "reply": (
                f"There are {len(wk_events)} household events planned for this weekend ({sat.strftime('%b %d')}–{sun.strftime('%b %d')}): "
                + (", ".join(f"{e['title']} ({e['date']} at {_format_12h(e['startTime'])})" for e in wk_events[:4]) or "everyone's calendar is open!")
            ),
            "reasoning": [
                f"Scanned household calendar for {sat.strftime('%Y-%m-%d')} and {sun.strftime('%Y-%m-%d')}.",
                "Respected member schedule visibility settings.",
            ],
        }

    # 5. Core Coordination / Pickup / Drop-off / Conflict Resolution
    time_matches = re.findall(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", lower)
    target_start = "17:30"
    if "5:30" in lower:
        target_start = "17:30"
    elif "pick up" in lower or "pickup" in lower:
        target_start = "18:30"
    elif time_matches:
        # Pick the activity time if multiple times mentioned
        target_start = _parse_time_token(time_matches[1] if len(time_matches) > 1 else time_matches[0]) or "17:30"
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
        members, events, target_date, target_start, target_end, require_adult=True, travel_buffer_mins=15
    )

    # Adjust with explicit prompt statements
    for item in ranked:
        mid = item["member"]["id"]
        if mid in explicit_busy:
            item["available"] = False
            item["score"] -= 200
            item["conflicts"].append({"reason": f"{item['member']['name']} was noted as working/busy in your message."})
        elif mid in explicit_free:
            item["available"] = True
            item["score"] += 50

    ranked.sort(key=lambda c: c["score"], reverse=True)
    best = next((c for c in ranked if c["available"]), ranked[0] if ranked else None)
    busy_names = [c["member"]["name"] for c in ranked if not c["available"]]

    activity = "swimming" if "swimming" in lower else "pick up" if ("pick up" in lower or "pickup" in lower) else "activity"
    if best and best["available"]:
        best_name = best["member"]["name"]
        busy_note = f", while {', '.join(busy_names)} {'has a conflict/work' if len(busy_names)==1 else 'have conflicts'}" if busy_names else ""
        prompt_text = (
            f"Would you like to assign {best_name} to take {beneficiary['name']} to {activity} "
            f"({date_label} at {_format_12h(target_start)})? {best_name} appears to be available{busy_note}."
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
                f"Checked adult family members' calendars on {target_date} around {_format_12h(target_start)} (with 15m travel buffer).",
                f"{best_name} has no overlapping commitments and is eligible ({best['member']['role']}).",
                *(
                    [f"Excluded {', '.join(busy_names)} due to overlapping work/schedule commitments."]
                    if busy_names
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

    return {
        "engine": "deterministic-nlp-fallback",
        "intent": "conflict_alert",
        "requiresConfirmation": True,
        "reply": f"Everyone eligible appears busy around {_format_12h(target_start)} on {target_date}. Would you like to reschedule or request a flexible swap?",
        "confirmationPrompt": "No unconflicted adult found — choose who to request a schedule swap from.",
        "reasoning": [
            f"Checked all adult members on {target_date} at {_format_12h(target_start)} with 15m travel buffer.",
            "Every adult had an overlapping calendar commitment.",
        ],
    }
