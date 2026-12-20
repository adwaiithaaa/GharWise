"""Phase 3-7 & Phase 9: Tara 4.0 contextual reasoning, follow-up resolution,
fairness-aware coordination, proactive gap detection, and revalidated execution."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from .permissions import has_permission
from .tara_context import (
    _compute_member_workload,
    _member_preferred_nickname,
    sanitize_untrusted_text,
)
from .tara_memory import (
    check_memory_safety,
    detect_memory_command,
    filter_active_memories,
    find_matching_memories,
    upsert_memory,
)

TARA_EXTENDED_INTENTS = {
    "assign_task",
    "reschedule_event",
    "create_event",
    "create_task",
    "update_task",
    "add_groceries",
    "create_reminder",
    "create_event_plan",
    "availability_query",
    "workload_comparison",
    "daily_focus",
    "bill_lookup",
    "schedule_summary",
    "memory_review",
    "memory_save",
    "memory_forget",
    "follow_up",
    "general_question",
}

_FOLLOWUP_TOKENS = (
    "it",
    "that",
    "this",
    "instead",
    "them",
    "those",
    "next saturday",
    "next sunday",
    "the cake",
    "remind me about the cake",
)


def _nick_for(viewer: Optional[Dict[str, Any]]) -> str:
    if not viewer:
        return "there"
    return _member_preferred_nickname(viewer)


def validate_tara_spec(
    raw: Any,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    reference_date: str,
) -> Optional[Dict[str, Any]]:
    """Strictly validate extended Gemini JSON output into a safe backend spec."""
    if not isinstance(raw, dict):
        return None
    intent = str(raw.get("intent") or "").strip()
    if intent not in TARA_EXTENDED_INTENTS:
        return None

    def _clean(key: str, max_len: int = 160) -> Optional[str]:
        val = raw.get(key)
        if not isinstance(val, str):
            return None
        cleaned = sanitize_untrusted_text(val, max_len)
        return cleaned or None

    def _resolve_member(name: Optional[str]) -> Optional[str]:
        if not name:
            return None
        low = name.strip().lower()
        for m in members:
            nick = _member_preferred_nickname(m).lower()
            if low in (
                (m.get("name") or "").strip().lower(),
                (m.get("displayName") or "").strip().lower(),
                nick,
            ):
                return m["id"]
        return None

    member_name = _clean("memberName", 80)
    beneficiary_name = _clean("beneficiaryName", 80)
    spec: Dict[str, Any] = {
        "intent": intent,
        "memberId": _resolve_member(member_name),
        "beneficiaryId": _resolve_member(beneficiary_name),
        "memberName": member_name,
        "beneficiaryName": beneficiary_name,
        "taskTitle": _clean("taskTitle", 140),
        "eventTitle": _clean("eventTitle", 140),
        "memoryContent": _clean("memoryContent", 240),
        "memoryScope": _clean("memoryScope", 20),
        "missingInfoQuestion": _clean("missingInfoQuestion", 220),
        "explanation": _clean("explanation", 400),
        "refersToPrevious": bool(raw.get("refersToPrevious", False)),
    }

    raw_date = raw.get("date")
    if isinstance(raw_date, str):
        d = raw_date.strip()
        try:
            datetime.strptime(d, "%Y-%m-%d")
            spec["date"] = d
        except ValueError:
            pass

    for tkey in ("startTime", "endTime"):
        tval = raw.get(tkey)
        if isinstance(tval, str) and re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", tval.strip()):
            spec[tkey] = tval.strip()

    prio = raw.get("priority")
    if prio in ("High", "Medium", "Low"):
        spec["priority"] = prio

    raw_groceries = raw.get("groceries")
    if isinstance(raw_groceries, list):
        items = [sanitize_untrusted_text(str(g), 60) for g in raw_groceries[:10]]
        spec["groceries"] = [x for x in items if x]

    return spec


def _parse_date_phrase(text: str, reference_date: str) -> Optional[str]:
    low = text.lower()
    try:
        base = datetime.strptime(reference_date, "%Y-%m-%d")
    except ValueError:
        base = datetime.now()
        reference_date = base.strftime("%Y-%m-%d")

    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if iso:
        try:
            datetime.strptime(iso.group(1), "%Y-%m-%d")
            return iso.group(1)
        except ValueError:
            pass

    if "today" in low or "tonight" in low:
        return reference_date
    if "tomorrow" in low:
        return (base + timedelta(days=1)).strftime("%Y-%m-%d")
    if "this weekend" in low or "weekend" in low:
        days_to_sat = (5 - base.weekday()) % 7
        if days_to_sat == 0 and base.weekday() != 5:
            days_to_sat = 6
        return (base + timedelta(days=days_to_sat)).strftime("%Y-%m-%d")

    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for idx, name in enumerate(weekdays):
        if name in low:
            days_ahead = (idx - base.weekday()) % 7
            if f"next {name}" in low:
                days_ahead = days_ahead + 7 if days_ahead > 0 else 7
            elif days_ahead == 0:
                days_ahead = 7
            return (base + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    return None


def compute_fairness_penalties(
    members: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    reference_date: str,
) -> Dict[str, Dict[str, Any]]:
    """Compute per-member weekly effort & assignment fairness metrics."""
    workloads: Dict[str, Dict[str, Any]] = {}
    for m in members:
        mid = m["id"]
        workloads[mid] = _compute_member_workload(mid, tasks, events, reference_date)
    return workloads


def extract_conversation_reference(
    instruction: str,
    result: Dict[str, Any],
    events: List[Dict[str, Any]],
    existing_ref: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Track what household event/occasion/task this turn refers to for follow-ups."""
    action = result.get("proposedAction") or {}
    ref: Dict[str, Any] = dict(existing_ref or {})

    if action.get("eventId"):
        ev = next((e for e in events if e.get("id") == action["eventId"]), None)
        ref = {
            "kind": "event",
            "eventId": action["eventId"],
            "title": (ev or {}).get("title") or action.get("title") or ref.get("title", ""),
            "date": action.get("date") or (ev or {}).get("date") or ref.get("date", ""),
            "startTime": action.get("startTime") or (ev or {}).get("startTime") or "",
            "endTime": action.get("endTime") or (ev or {}).get("endTime") or "",
        }
    elif action.get("type") in ("create_festive_plan", "create_event_plan", "create_event"):
        ref = {
            "kind": "event_plan",
            "title": action.get("title") or ref.get("title", ""),
            "topic": action.get("title") or ref.get("topic", ""),
            "occasion": action.get("occasion") or ref.get("occasion", ""),
            "date": action.get("date") or ref.get("date", ""),
        }
    elif action.get("type") in ("create_task", "assign_responsibility", "create_reminder"):
        ref = {
            **ref,
            "lastTaskTitle": action.get("title", ""),
            "date": action.get("date") or action.get("dueDate") or ref.get("date", ""),
        }
    else:
        low = instruction.lower()
        bday = re.search(r"([a-z']+)'?s\s+birthday", low)
        if bday:
            who = bday.group(1).strip("' ").capitalize()
            ref = {
                "kind": "occasion",
                "topic": f"{who}'s birthday",
                "title": f"{who}'s birthday",
                "occasion": "Birthday",
                "date": _parse_date_phrase(instruction, result.get("referenceDate") or datetime.now().strftime("%Y-%m-%d")) or ref.get("date", ""),
            }
        elif any(w in low for w in ("birthday", "anniversary", "party", "dinner", "gathering")):
            matched_ev = next(
                (e for e in events if any(tok in (e.get("title") or "").lower() for tok in ("birthday", "party", "dinner", "gathering")) and (e.get("title") or "").lower().split()[0] in low),
                None,
            )
            if matched_ev:
                ref = {
                    "kind": "event",
                    "eventId": matched_ev["id"],
                    "title": matched_ev["title"],
                    "date": matched_ev.get("date", ""),
                    "startTime": matched_ev.get("startTime", ""),
                    "endTime": matched_ev.get("endTime", ""),
                }
            else:
                ref = {
                    "kind": "occasion",
                    "topic": sanitize_untrusted_text(instruction, 70),
                    "title": "Household celebration",
                    "occasion": "Birthday" if "birthday" in low else "Family Gathering",
                    "date": _parse_date_phrase(instruction, datetime.now().strftime("%Y-%m-%d")) or "",
                }
        else:
            for ev in events:
                title = (ev.get("title") or "").strip()
                if title and title.lower() in low:
                    ref = {
                        "kind": "event",
                        "eventId": ev["id"],
                        "title": title,
                        "date": ev.get("date", ""),
                        "startTime": ev.get("startTime", ""),
                        "endTime": ev.get("endTime", ""),
                    }
                    break
    return ref


def handle_memory_turn(
    instruction: str,
    viewer: Optional[Dict[str, Any]],
    user_key: str,
    household_id: str,
    user_memories: List[Dict[str, Any]],
    household_memories: List[Dict[str, Any]],
    conversation_turns: List[Dict[str, Any]],
    repo: Any = None,
    can_manage_household_memory: bool = True,
) -> Optional[Dict[str, Any]]:
    """Handle explicit memory review, remember, and forget commands deterministically."""
    cmd = detect_memory_command(instruction)
    if not cmd:
        return None
    nick = _nick_for(viewer)
    action = cmd["command"]

    if action == "review_personal":
        active = filter_active_memories(user_memories)
        if not active:
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_review",
                "requiresConfirmation": False,
                "taraExpression": "curious",
                "reply": f"{nick}, I haven't saved any personal preferences for you yet. Tell me things like 'Remember that I prefer shopping on Saturdays' or edit them anytime in Settings.",
                "reasoning": ["Checked only your private user memory store (other household members cannot see this)."],
                "followUpSuggestions": [
                    "Remember that I prefer shopping on Saturdays",
                    "What household routines have you remembered?",
                ],
            }
        lines = [f"• {m['content']} ({m.get('factStatus', 'confirmed')})" for m in active[:8]]
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "memory_review",
            "requiresConfirmation": False,
            "taraExpression": "happy",
            "reply": f"Here is what I remember for you, {nick} (private to your account):\n" + "\n".join(lines),
            "reasoning": [
                f"Retrieved {len(active)} active personal memory item(s) scoped strictly to your account.",
                "You can ask me to forget any item or manage memories in Settings.",
            ],
            "followUpSuggestions": ["Forget one of my preferences", "What should I focus on today?"],
        }

    if action == "review_household":
        active_hh = filter_active_memories(household_memories)
        if not active_hh:
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_review",
                "requiresConfirmation": False,
                "taraExpression": "curious",
                "reply": f"No shared household routines have been saved yet, {nick}. You can tell me one — like 'Remember this household routine: Sunday mornings are for groceries.'",
                "reasoning": ["Checked shared household memory store for your current household only."],
                "followUpSuggestions": [
                    "Remember this household routine: Sunday morning grocery run",
                    "What household responsibilities need attention?",
                ],
            }
        lines = [f"• {m['content']} ({m.get('category', 'routine')})" for m in active_hh[:8]]
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "memory_review",
            "requiresConfirmation": False,
            "taraExpression": "happy",
            "reply": f"Here are the household routines I remember:\n" + "\n".join(lines),
            "reasoning": [
                f"Retrieved {len(active_hh)} shared household memory item(s) authorized for this household.",
                "Private member memories are kept separate and never shown here.",
            ],
            "followUpSuggestions": ["What should I focus on today?", "Compare everyone's workload this week"],
        }

    if action == "remember":
        content = cmd["content"]
        scope = cmd["scope"]
        safety_err = check_memory_safety(content)
        if safety_err:
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_blocked",
                "requiresConfirmation": False,
                "taraExpression": "concerned",
                "reply": safety_err,
                "reasoning": ["Memory privacy guardrail blocked sensitive credentials or restricted personal data."],
            }

        if scope == "household" and not can_manage_household_memory:
            scope = "personal"

        # Ask before remembering if phrasing sounds tentative or ambiguous
        if cmd.get("ambiguous"):
            candidate = {
                "id": f"cand-{uuid.uuid4().hex[:8]}",
                "scope": scope,
                "content": sanitize_untrusted_text(content, 240),
                "category": "preference",
                "factStatus": "inferred",
            }
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_confirm",
                "requiresConfirmation": True,
                "taraExpression": "curious",
                "reply": f"Should I remember that as a {scope} preference, {nick}: \"{candidate['content']}\"?",
                "confirmationPrompt": f"Save to {scope} memory?",
                "proposedMemories": [candidate],
                "proposedAction": {
                    "type": "save_memory",
                    "title": f"Remember ({scope}): {candidate['content']}",
                    "memoryScope": scope,
                    "memoryContent": candidate["content"],
                },
                "reasoning": ["Tara asks before permanently saving tentative or ambiguous preferences."],
            }

        existing = household_memories if scope == "household" else user_memories
        record, updated_existing, err = upsert_memory(
            existing,
            scope=scope,
            content=content,
            user_key=user_key,
            household_id=household_id,
            member_id=str((viewer or {}).get("id") or ""),
            member_name=str((viewer or {}).get("name") or "Member"),
            fact_status="confirmed",
            source="explicit_user",
            confidence=1.0,
        )
        if err or not record:
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_blocked",
                "requiresConfirmation": False,
                "taraExpression": "concerned",
                "reply": err or "I couldn't save that memory.",
                "reasoning": ["Memory validation rejected invalid content."],
            }
        if repo is not None:
            if scope == "household":
                repo.put_household_memory(household_id, record)
            elif user_key:
                repo.put_user_memory(user_key, record)
        verb = "Updated" if updated_existing else "Got it — I'll remember"
        scope_note = "household routines" if scope == "household" else "personal preferences"
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "memory_save",
            "requiresConfirmation": False,
            "taraExpression": "celebrating",
            "reply": f"{verb} in your {scope_note}, {nick}: \"{record['content']}\".",
            "memoriesApplied": [record],
            "reasoning": [
                f"Stored as a confirmed {scope} memory (deduplicated against existing records)." if updated_existing else f"Saved directly as a confirmed {scope} memory.",
            ],
            "followUpSuggestions": [
                "What do you remember about me?" if scope == "personal" else "What household routines have you remembered?",
            ],
        }

    if action in ("forget_query", "forget_last"):
        query = cmd.get("query", "")
        matches: List[Dict[str, Any]] = []
        if action == "forget_last":
            sorted_personal = sorted(
                filter_active_memories(user_memories),
                key=lambda m: str(m.get("updatedAt") or ""),
                reverse=True,
            )
            if sorted_personal:
                matches = [sorted_personal[0]]
        else:
            pool = list(user_memories)
            if cmd.get("scope") == "household" or not pool:
                pool = list(household_memories) + list(user_memories)
            matches = find_matching_memories(pool, query)

        if not matches:
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_forget",
                "requiresConfirmation": False,
                "taraExpression": "curious",
                "reply": f"I couldn't find a saved memory matching \"{query or 'that'}\", {nick}. You can check all saved memories in Settings or ask 'What do you remember about me?'.",
                "reasoning": ["No matching active memory was found to delete."],
            }

        target = matches[0]
        target_scope = target.get("scope", "personal")
        if target_scope == "household" and not can_manage_household_memory:
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "memory_blocked",
                "requiresConfirmation": False,
                "taraExpression": "concerned",
                "reply": "You don't have permission to delete shared household memories.",
                "reasoning": ["RBAC prevents removing shared household memories without permission."],
            }
        if repo is not None:
            if target_scope == "household":
                repo.delete_household_memory(household_id, target["id"])
            elif user_key:
                repo.delete_user_memory(user_key, target["id"])
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "memory_forget",
            "requiresConfirmation": False,
            "taraExpression": "happy",
            "reply": f"Done, {nick} — I've forgotten \"{target['content']}\".",
            "reasoning": [f"Removed {target_scope} memory '{target['id']}'."],
            "followUpSuggestions": ["What do you remember about me?"],
        }

    return None


def handle_daily_focus_turn(
    viewer: Dict[str, Any],
    members: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    bills: List[Dict[str, Any]],
    groceries: List[Dict[str, Any]],
    reference_date: str,
    detect_conflicts_fn: Any,
) -> Dict[str, Any]:
    """Build a prioritized, multi-source daily action brief for the viewer."""
    nick = _nick_for(viewer)
    vid = viewer.get("id", "")
    prio_rank = {"High": 0, "Medium": 1, "Low": 2}

    my_open_tasks = [
        t for t in tasks if t.get("assignedToId") == vid and t.get("status") != "Completed"
    ]
    my_open_tasks.sort(
        key=lambda t: (
            0 if (t.get("dueDate") and t["dueDate"] < reference_date) else 1 if t.get("dueDate") == reference_date else 2,
            prio_rank.get(str(t.get("priority") or "Medium"), 1),
            str(t.get("dueDate") or "9999-12-31"),
        )
    )
    overdue = [t for t in my_open_tasks if t.get("dueDate") and t["dueDate"] < reference_date]
    due_today = [t for t in my_open_tasks if t.get("dueDate") == reference_date]

    my_events_today = [
        e for e in events if e.get("date") == reference_date and vid in (e.get("memberId"), e.get("assignedToId"))
    ]
    my_events_today.sort(key=lambda e: str(e.get("startTime") or "00:00"))

    conflicts_today = []
    for ev in my_events_today:
        confs = detect_conflicts_fn(
            events,
            vid,
            reference_date,
            ev.get("startTime", "09:00"),
            ev.get("endTime", "10:00"),
            travel_buffer_mins=15,
            personal_schedules=personal_schedules,
            exclude_event_id=ev.get("id"),
        )
        conflicts_today.extend(confs)

    soon_limit = (datetime.strptime(reference_date, "%Y-%m-%d") + timedelta(days=5)).strftime("%Y-%m-%d")
    urgent_bills = [
        b for b in bills if b.get("status") != "Paid" and str(b.get("dueDate") or "9999-12-31") <= soon_limit
    ]
    urgent_groceries = [
        g for g in groceries if not g.get("purchased") and (g.get("assignedToId") == vid or g.get("priority") == "High")
    ]

    bullets: List[str] = []
    reasoning: List[str] = [
        f"Checked your tasks ({len(my_open_tasks)} open), today's calendar/schedules ({len(my_events_today)} event(s)), unpaid bills, and high-priority groceries.",
    ]

    if overdue:
        bullets.append(f"Overdue first: {overdue[0]['title']} (was due {overdue[0]['dueDate']})")
    if conflicts_today:
        bullets.append(f"Schedule conflict today: {conflicts_today[0].get('reason', 'Overlapping commitments')}")
    if due_today:
        bullets.append(f"Due today: {', '.join(t['title'] for t in due_today[:2])}")
    elif my_open_tasks and not overdue:
        bullets.append(f"Top open task: {my_open_tasks[0]['title']} (due {my_open_tasks[0].get('dueDate', 'soon')}, {my_open_tasks[0].get('priority', 'Medium')})")
    if my_events_today:
        bullets.append(f"Today's commitment: {my_events_today[0].get('title', 'Event')} at {my_events_today[0].get('startTime', '')}")
    if urgent_bills:
        bullets.append(f"Bill due soon: {urgent_bills[0]['title']} (due {urgent_bills[0]['dueDate']})")
    if urgent_groceries:
        bullets.append(f"Grocery run item: {', '.join(g['name'] for g in urgent_groceries[:3])}")

    if not bullets:
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "daily_focus",
            "requiresConfirmation": False,
            "taraExpression": "happy",
            "reply": f"Your plate looks calm today, {nick}! You have no overdue tasks, conflicts, or urgent bills right now.",
            "reasoning": reasoning,
            "followUpSuggestions": [
                "What household responsibilities need attention?",
                "Who has the most responsibilities this week?",
            ],
        }

    expr = "alert" if (overdue or conflicts_today) else "happy"
    return {
        "engine": "deterministic-nlp-fallback",
        "intent": "daily_focus",
        "requiresConfirmation": False,
        "taraExpression": expr,
        "reply": f"Here is what I'd focus on today, {nick}:\n" + "\n".join(f"• {b}" for b in bullets[:5]),
        "conflictsDetected": conflicts_today[:3],
        "reasoning": reasoning,
        "followUpSuggestions": [
            "Help us plan the weekend" if not conflicts_today else "Reschedule my conflicting event",
            "What household responsibilities need attention?",
        ],
    }


def handle_workload_comparison_turn(
    instruction: str,
    viewer: Optional[Dict[str, Any]],
    members: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    reference_date: str,
    has_declared_availability_fn: Any,
) -> Dict[str, Any]:
    """Deterministically rank household workload and propose fair rebalancing if warranted."""
    nick = _nick_for(viewer)
    lower = instruction.lower()
    wants_most = any(w in lower for w in ("most", "busiest", "heaviest", "overloaded", "imbalance", "compare"))
    workloads = compute_fairness_penalties(members, tasks, events, reference_date)

    rows = []
    for m in members:
        w = workloads[m["id"]]
        sched_avail = any(
            s.get("memberId") == m["id"] and s.get("entryType", "busy") == "available"
            for s in personal_schedules
        )
        rows.append({
            "member": m,
            "workload": w,
            "hasDeclaredAvail": sched_avail,
        })

    rows.sort(key=lambda r: r["workload"]["effortScore"], reverse=wants_most)
    if not rows:
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "workload_comparison",
            "requiresConfirmation": False,
            "taraExpression": "curious",
            "reply": "There are no members in this household yet to compare workload.",
            "reasoning": [],
        }

    top = rows[0]
    summary_parts = [
        f"{r['member']['name']} ({r['workload']['openTaskCount']} open task(s), {r['workload']['upcomingEventCount']} event(s), effort {r['workload']['effortScore']})"
        for r in rows
    ]

    # Check if rebalancing makes sense (an overloaded member + an eligible adult with declared availability)
    adults = [r for r in rows if r["member"].get("role") != "Child"]
    proposed_action = None
    recommendations = []
    rebalance_note = ""
    if len(adults) >= 2:
        heaviest = max(adults, key=lambda r: r["workload"]["effortScore"])
        lightest = min(adults, key=lambda r: r["workload"]["effortScore"])
        gap = heaviest["workload"]["effortScore"] - lightest["workload"]["effortScore"]
        if heaviest["member"]["id"] != lightest["member"]["id"] and gap >= 4:
            moveable_task = next(
                (
                    t
                    for t in tasks
                    if t.get("assignedToId") == heaviest["member"]["id"]
                    and t.get("status") != "Completed"
                ),
                None,
            )
            if moveable_task and lightest["hasDeclaredAvail"]:
                proposed_action = {
                    "type": "update_task",
                    "taskId": moveable_task["id"],
                    "title": f"Reassign '{moveable_task['title']}' to {lightest['member']['name']}",
                    "assignedToId": lightest["member"]["id"],
                    "dueDate": moveable_task.get("dueDate", reference_date),
                    "priority": moveable_task.get("priority", "Medium"),
                }
                rebalance_note = (
                    f" {heaviest['member']['name']} carries {gap:.0f} more effort points than {lightest['member']['name']}. "
                    f"Since {lightest['member']['name']} has declared availability, you can confirm moving '{moveable_task['title']}' to {lightest['member']['name']}."
                )
                recommendations.append({
                    "memberId": lightest["member"]["id"],
                    "memberName": lightest["member"]["name"],
                    "role": lightest["member"].get("role", "Member"),
                    "date": moveable_task.get("dueDate", reference_date),
                    "availabilityState": "Available",
                    "dayLoadCount": lightest["workload"]["openTaskCount"],
                    "explanation": f"Lowest workload ({lightest['workload']['effortScore']} pts) with declared availability.",
                    "requiresConfirmation": True,
                    "action": proposed_action,
                })
            elif moveable_task:
                rebalance_note = (
                    f" {heaviest['member']['name']} carries more load than {lightest['member']['name']}, "
                    f"but {lightest['member']['name']}'s availability is Unknown so I won't reassign without confirmation."
                )

    lead = (
        f"{top['member']['name']} currently has the heaviest load this week"
        if wants_most
        else f"{top['member']['name']} currently has the lightest load this week"
    )
    return {
        "engine": "deterministic-nlp-fallback",
        "intent": "workload_comparison",
        "requiresConfirmation": bool(proposed_action),
        "taraExpression": "concerned" if rebalance_note else "happy",
        "reply": f"{lead}, {nick}. Breakdown: {'; '.join(summary_parts)}.{rebalance_note}",
        "confirmationPrompt": f"Reassign '{proposed_action['title']}'?" if proposed_action else None,
        "recommendedMemberId": lightest["member"]["id"] if proposed_action else top["member"]["id"],
        "recommendedMemberName": lightest["member"]["name"] if proposed_action else top["member"]["name"],
        "proposedAction": proposed_action,
        "recommendations": recommendations,
        "reasoning": [
            "Calculated workload deterministically using open task count, priority weights (High=3, Medium=2, Low=1), overdue items, and upcoming events.",
            "Only adults with declared availability are suggested for automatic rebalancing.",
        ],
        "followUpSuggestions": [
            "What household responsibilities need attention?",
            "What should I focus on today?",
        ],
    }


def resolve_conversational_followup(
    instruction: str,
    conversation_context: Optional[Dict[str, Any]],
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    groceries: List[Dict[str, Any]],
    reference_date: str,
    viewer: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Resolve conversational pronouns/follow-ups like 'Next Saturday', 'Yes, and remind me about the cake', or 'Move it to Sunday'."""
    if not conversation_context:
        return None
    recent = conversation_context.get("recentTurns") or []
    last_ref = conversation_context.get("lastReferencedEntity") or {}
    if not recent and not last_ref:
        return None

    low = instruction.strip().lower()
    nick = _nick_for(viewer)
    last_topic = str(last_ref.get("topic") or last_ref.get("title") or "").strip()
    last_date = str(last_ref.get("date") or "").strip()
    last_kind = str(last_ref.get("kind") or "").strip()
    last_event_id = str(last_ref.get("eventId") or "").strip()

    # 1. Ambiguous or targeted reschedule follow-up: "Move it to Sunday instead"
    if any(w in low for w in ("move it", "shift it", "reschedule it", "move that", "change it to")) and ("to " in low or _parse_date_phrase(instruction, reference_date)):
        target_date = _parse_date_phrase(instruction, reference_date) or last_date or reference_date
        if last_event_id:
            ev = next((e for e in events if e.get("id") == last_event_id), None)
            if ev:
                # Re-use coordinator's reschedule slot finder cleanly by returning a spec hint
                return {"_resolvedSpec": {
                    "intent": "reschedule_event",
                    "eventTitle": ev.get("title"),
                    "eventId": ev["id"],
                    "date": target_date,
                }}
        # Check if an upcoming event matches last_topic or if there are multiple ambiguous events
        upcoming = [e for e in events if str(e.get("date") or "") >= reference_date]
        if last_topic:
            matched = [e for e in upcoming if last_topic.lower() in (e.get("title") or "").lower()]
            if len(matched) == 1:
                return {"_resolvedSpec": {
                    "intent": "reschedule_event",
                    "eventTitle": matched[0].get("title"),
                    "eventId": matched[0]["id"],
                    "date": target_date,
                }}
        if len(upcoming) > 1:
            choices = ", ".join(f"'{e['title']}' ({e['date']})" for e in upcoming[:3])
            return {
                "engine": "deterministic-nlp-fallback",
                "intent": "clarification_needed",
                "requiresConfirmation": False,
                "taraExpression": "curious",
                "reply": f"Just to be sure I move the right thing, {nick} — which event do you mean: {choices}?",
                "reasoning": ["Multiple upcoming events exist and 'it' did not uniquely identify a single event."],
                "followUpSuggestions": [f"Reschedule {e['title']} to {target_date}" for e in upcoming[:2]],
            }

    # 2. Multi-turn event planning follow-up ("Next Saturday." after "We need to organise Dad's birthday.")
    parsed_date = _parse_date_phrase(instruction, reference_date)
    if (
        last_kind in ("occasion", "event_plan")
        and parsed_date
        and len(low.split()) <= 8
        and any(w in low for w in ("saturday", "sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "tomorrow", "weekend", "next "))
    ):
        title = last_topic or "Family celebration"
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "create_event_plan",
            "requiresConfirmation": True,
            "taraExpression": "happy",
            "reply": f"Got it, {nick} — I've noted {parsed_date} for {title}! Should I help organise the preparations and add it to the calendar?",
            "confirmationPrompt": f"Add '{title}' on {parsed_date} with starter preparation tasks?",
            "reasoning": [
                f"Connected '{instruction.strip()}' to '{title}' from the previous turn.",
                "Waiting for your confirmation before modifying the household calendar or tasks.",
            ],
            "proposedAction": {
                "type": "create_festive_plan",
                "title": title,
                "date": parsed_date,
                "occasion": last_ref.get("occasion") or "Birthday",
                "tasks": [
                    {
                        "title": f"Order/prepare cake for {title}",
                        "suggestedAssigneeId": (viewer or {}).get("id", ""),
                        "suggestedAssigneeName": (viewer or {}).get("name", "Member"),
                        "category": "Celebration",
                    },
                    {
                        "title": f"Confirm guest list & timing for {title}",
                        "suggestedAssigneeId": (viewer or {}).get("id", ""),
                        "suggestedAssigneeName": (viewer or {}).get("name", "Member"),
                        "category": "Celebration",
                    },
                ],
                "groceries": ["Birthday cake", "Candles & decorations"],
            },
            "followUpSuggestions": [
                "Yes, and remind me about the cake",
                "What grocery items will we need?",
            ],
        }

    # 3. Task/reminder follow-up referencing ongoing topic ("Yes, and remind me about the cake.")
    if last_topic and (
        any(tok in low for tok in ("remind me", "the cake", "the gift", "decorations", "add ", "also ", "yes"))
        and len(low.split()) <= 14
    ):
        subject = re.sub(r"^(yes,?\s*)?(and\s+)?(please\s+)?(remind me about|don't let me forget|add)\s+", "", low, flags=re.IGNORECASE).strip(" .!?")
        if subject in ("it", "that", ""):
            subject = "preparation details"
        due = last_date or parsed_date or reference_date
        task_title = f"{subject.capitalize()} for {last_topic}"
        return {
            "engine": "deterministic-nlp-fallback",
            "intent": "create_reminder",
            "requiresConfirmation": True,
            "taraExpression": "happy",
            "reply": f"Of course, {nick}! I'll link '{subject}' to {last_topic} ({due}). Want me to add \"{task_title}\" to your tasks & reminders?",
            "confirmationPrompt": f"Create reminder task '{task_title}' due {due}?",
            "reasoning": [
                f"Resolved '{subject}' in the context of '{last_topic}' from earlier in this conversation.",
                "Confirmation required before creating tasks or groceries.",
            ],
            "proposedAction": {
                "type": "create_task",
                "title": task_title,
                "assignedToId": (viewer or {}).get("id", ""),
                "dueDate": due,
                "priority": "High",
                "category": "Celebration",
                "groceries": [subject.capitalize()] if "cake" in low or "snack" in low or "drink" in low else [],
            },
            "followUpSuggestions": [
                f"Who can help prepare {last_topic}?",
                "What groceries are missing?",
            ],
        }

    return None


def extend_proactive_suggestions(
    emit_fn: Any,
    members: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    personal_schedules: List[Dict[str, Any]],
    groceries: List[Dict[str, Any]],
    bills: List[Dict[str, Any]],
    notifications: List[Dict[str, Any]],
    reference_date: str,
    horizon_end: str,
    existing_keys: set,
) -> None:
    """Append Phases 5 proactive suggestions (5–10) cleanly without breaking base scanner."""
    adults = [m for m in members if m.get("role") != "Child"]
    soon_5 = (datetime.strptime(reference_date, "%Y-%m-%d") + timedelta(days=5)).strftime("%Y-%m-%d")
    soon_3 = (datetime.strptime(reference_date, "%Y-%m-%d") + timedelta(days=3)).strftime("%Y-%m-%d")

    # 5. Workload imbalance
    if len(adults) >= 2:
        adult_loads = [
            (m, _compute_member_workload(m["id"], tasks, events, reference_date))
            for m in adults
        ]
        heaviest_m, heaviest_w = max(adult_loads, key=lambda pair: pair[1]["effortScore"])
        lightest_m, lightest_w = min(adult_loads, key=lambda pair: pair[1]["effortScore"])
        gap = heaviest_w["effortScore"] - lightest_w["effortScore"]
        if heaviest_m["id"] != lightest_m["id"] and heaviest_w["openTaskCount"] >= 3 and gap >= 4:
            moveable = next(
                (t for t in tasks if t.get("assignedToId") == heaviest_m["id"] and t.get("status") != "Completed"),
                None,
            )
            emit_fn(
                "workload_imbalance",
                f"workload_imbalance:{heaviest_m['id']}:{lightest_m['id']}",
                householdId=heaviest_m.get("householdId", ""),
                title=f"Rebalance load from {heaviest_m['name']}",
                summary=f"{heaviest_m['name']} has {heaviest_w['openTaskCount']} open tasks vs {lightest_w['openTaskCount']} for {lightest_m['name']}.",
                recommendedMemberId=lightest_m["id"],
                relatedTaskId=moveable["id"] if moveable else None,
                date=reference_date,
                priority="Medium",
                reasoning=[
                    f"{heaviest_m['name']} has effort score {heaviest_w['effortScore']} vs {lightest_w['effortScore']} for {lightest_m['name']}.",
                    "Confirm before reassigning any responsibility.",
                ],
                proposedAction=(
                    {
                        "type": "update_task",
                        "taskId": moveable["id"],
                        "title": f"Reassign '{moveable['title']}' to {lightest_m['name']}",
                        "assignedToId": lightest_m["id"],
                    }
                    if moveable
                    else None
                ),
            )

    # 6. Upcoming events with missing preparations (birthday, festival, party, dinner)
    prep_keywords = ("birthday", "party", "festival", "diwali", "christmas", "eid", "anniversary", "dinner", "gathering")
    for ev in events:
        d = str(ev.get("date") or "")
        title_low = str(ev.get("title") or "").lower()
        if not (reference_date <= d <= horizon_end) or not any(k in title_low for k in prep_keywords):
            continue
        first_word = next((w for w in re.findall(r"[a-z]+", title_low) if len(w) > 3 and w not in ("family", "with")), "")
        has_related_task = any(
            t.get("status") != "Completed" and (
                (first_word and first_word in str(t.get("title") or "").lower())
                or t.get("dueDate") == d
            )
            for t in tasks
        )
        if not has_related_task:
            owner_id = ev.get("assignedToId") or ev.get("memberId") or (adults[0]["id"] if adults else "")
            emit_fn(
                "event_prep_missing",
                f"event_prep_missing:{ev['id']}",
                householdId=ev.get("householdId", ""),
                title=f"Plan preparations for '{ev.get('title', 'Event')}'",
                summary=f"'{ev.get('title', 'Event')}' is coming up on {d}, with no preparation tasks scheduled yet.",
                recommendedMemberId=owner_id,
                relatedEventId=ev.get("id"),
                date=d,
                priority="Medium",
                reasoning=[
                    f"Event '{ev.get('title')}' is on {d}, within the coordination horizon.",
                    "No open preparation tasks match this event yet.",
                ],
                proposedAction={
                    "type": "create_task",
                    "title": f"Prepare for {ev.get('title', 'Event')}",
                    "assignedToId": owner_id,
                    "dueDate": d,
                    "priority": "Medium",
                    "category": "Coordination",
                },
            )

    # 7. Missing grocery items for planned gatherings or recurring staples
    if events and any(any(k in str(e.get("title") or "").lower() for k in ("dinner", "birthday", "party", "festival", "gathering")) and reference_date <= str(e.get("date") or "") <= horizon_end for e in events):
        pending_groceries = [g for g in groceries if not g.get("purchased")]
        if not pending_groceries:
            target_ev = next(
                e for e in events
                if any(k in str(e.get("title") or "").lower() for k in ("dinner", "birthday", "party", "festival", "gathering"))
                and reference_date <= str(e.get("date") or "") <= horizon_end
            )
            owner_id = target_ev.get("assignedToId") or target_ev.get("memberId") or (adults[0]["id"] if adults else "")
            emit_fn(
                "grocery_missing",
                f"grocery_missing:{target_ev['id']}",
                householdId=target_ev.get("householdId", ""),
                title=f"Add groceries for '{target_ev.get('title')}'",
                summary=f"No pending grocery items are listed yet ahead of '{target_ev.get('title')}' on {target_ev.get('date')}.",
                recommendedMemberId=owner_id,
                relatedEventId=target_ev.get("id"),
                date=target_ev.get("date", reference_date),
                priority="Medium",
                reasoning=["Upcoming celebration/dinner has zero pending grocery items."],
            )

    # 8. Approaching or overdue bill deadlines
    for b in bills:
        if b.get("status") == "Paid":
            continue
        due = str(b.get("dueDate") or "")
        if not due or due > soon_5:
            continue
        is_past = due < reference_date
        owner_id = b.get("createdById") or (adults[0]["id"] if adults else "")
        emit_fn(
            "bill_due_soon",
            f"bill_due_soon:{b['id']}",
            householdId=b.get("householdId", ""),
            title=f"{'Overdue' if is_past else 'Upcoming'} bill: {b.get('title', 'Bill')}",
            summary=f"{b.get('title', 'Bill')} (₹{b.get('amount', 0)}) is due on {due}.",
            recommendedMemberId=owner_id,
            date=due if due >= reference_date else reference_date,
            priority="High" if is_past or due <= soon_3 else "Medium",
            reasoning=[
                f"Bill '{b.get('title')}' is still {b.get('status', 'Upcoming')} with due date {due}.",
            ],
            proposedAction={
                "type": "create_task",
                "title": f"Pay {b.get('title', 'Bill')}",
                "assignedToId": owner_id,
                "dueDate": due if due >= reference_date else reference_date,
                "priority": "High",
                "category": "Bills",
            },
        )

    # 9. Unconfirmed responsibilities assigned to members
    for t in tasks:
        if t.get("status") == "Completed" or t.get("accepted", True):
            continue
        due = str(t.get("dueDate") or "")
        assignee_id = t.get("assignedToId")
        if not assignee_id or not due or due > horizon_end:
            continue
        emit_fn(
            "task_unconfirmed",
            f"task_unconfirmed:{t['id']}",
            householdId=t.get("householdId", ""),
            title=f"Confirm '{t.get('title', 'Task')}'",
            summary=f"Responsibility due {due} is still awaiting acceptance.",
            recommendedMemberId=assignee_id,
            relatedTaskId=t["id"],
            date=due,
            priority=t.get("priority", "Medium"),
            reasoning=["Assigned household responsibility has not yet been accepted by its assignee."],
        )

    # 10. Repeated completed tasks that could become recurring + unread critical alerts
    completed_titles: Dict[str, List[Dict[str, Any]]] = {}
    for t in tasks:
        if t.get("status") == "Completed":
            key = re.sub(r"\s+", " ", str(t.get("title") or "").strip().lower())
            if key:
                completed_titles.setdefault(key, []).append(t)
    for norm_title, grp in completed_titles.items():
        if len(grp) >= 2:
            latest = grp[-1]
            emit_fn(
                "recurring_pattern",
                f"recurring_pattern:{norm_title[:40]}",
                householdId=latest.get("householdId", ""),
                title=f"Make '{latest['title']}' a recurring routine?",
                summary=f"You've completed '{latest['title']}' {len(grp)} times recently.",
                recommendedMemberId=latest.get("assignedToId") or (adults[0]["id"] if adults else ""),
                date=reference_date,
                priority="Low",
                reasoning=[f"Detected {len(grp)} completed occurrences of '{latest['title']}'."],
            )


def execute_confirmed_action(
    repo: Any,
    config: Any,
    bundle: Dict[str, Any],
    viewer: Dict[str, Any],
    members_by_id: Dict[str, Dict[str, Any]],
    action: Dict[str, Any],
    decision: str,
    user_key: str,
    detect_conflicts_fn: Any,
    dispatch_notification_fn: Any,
    user_memories: Optional[List[Dict[str, Any]]] = None,
    household_memories: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Authoritatively revalidate permissions, state, and conflicts before mutating DB."""
    household_id = (bundle.get("household") or {}).get("id") or viewer.get("householdId", "")
    nick = _nick_for(viewer)

    if decision == "cancel":
        return 200, {
            "cancelled": True,
            "applied": False,
            "taraExpression": "happy",
            "message": f"No problem, {nick} — I've cancelled that proposal and left everything untouched.",
        }

    if not has_permission(viewer.get("role", ""), "confirm_ai_suggestion"):
        return 403, {"error": "You do not have permission to confirm coordinator actions."}

    action_type = str(action.get("type") or "").strip()
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def _validate_target_member(mid: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
        if not mid:
            return viewer["id"], None
        if mid not in members_by_id:
            return None, "Target member does not belong to this household."
        if mid != viewer["id"] and not has_permission(viewer.get("role", ""), "assign_any_task"):
            return None, "Access denied: you cannot assign responsibilities to another household member."
        return mid, None

    if action_type in ("assign_responsibility", "create_task", "create_reminder"):
        if not has_permission(viewer.get("role", ""), "create_task"):
            return 403, {"error": "Access denied: cannot create tasks."}
        assignee_id, err = _validate_target_member(action.get("assignedToId") or action.get("memberId"))
        if err or not assignee_id:
            return 403 if "denied" in (err or "").lower() else 400, {"error": err}
        title = sanitize_untrusted_text(action.get("title", ""), 140)
        if not title:
            return 400, {"error": "Task title is required."}
        due_date = str(action.get("dueDate") or action.get("date") or datetime.now().strftime("%Y-%m-%d"))
        try:
            datetime.strptime(due_date, "%Y-%m-%d")
        except ValueError:
            return 400, {"error": "The task due date is invalid."}
        start_t = action.get("startTime")
        end_t = action.get("endTime")
        conflicts = []
        if start_t and end_t:
            conflicts = detect_conflicts_fn(
                bundle.get("events", []),
                assignee_id,
                due_date,
                start_t,
                end_t,
                travel_buffer_mins=15,
                personal_schedules=bundle.get("personalSchedules", []),
            )
            if conflicts and not action.get("allowConflictOverride"):
                return 409, {
                    "error": f"Revalidation failed: {members_by_id[assignee_id]['name']} now has a conflict ({conflicts[0]['reason']}).",
                    "conflicts": conflicts,
                }
        created_task = {
            "id": f"tsk-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": title,
            "assignedToId": assignee_id,
            "createdById": viewer["id"],
            "dueDate": due_date,
            "priority": action.get("priority") if action.get("priority") in ("High", "Medium", "Low") else "High",
            "category": sanitize_untrusted_text(action.get("category") or ("Reminders" if action_type == "create_reminder" else "Coordination"), 40) or "Coordination",
            "status": "Pending",
            "accepted": assignee_id == viewer["id"],
            "notes": sanitize_untrusted_text(action.get("notes") or "", 240),
        }
        repo.put_entity("tasks", created_task, "TASK")

        created_groceries: List[Dict[str, Any]] = []
        for g_name in (action.get("groceries") or [])[:6]:
            g_clean = sanitize_untrusted_text(str(g_name), 60)
            if g_clean:
                g_item = {
                    "id": f"gro-{uuid.uuid4().hex[:8]}",
                    "householdId": household_id,
                    "name": g_clean,
                    "quantity": "1",
                    "unit": "pack",
                    "category": "Other",
                    "priority": "Medium",
                    "purchased": False,
                    "recurring": False,
                    "assignedToId": assignee_id,
                    "addedById": viewer["id"],
                    "createdById": viewer["id"],
                    "createdAt": now_iso,
                    "updatedAt": now_iso,
                }
                repo.put_entity("groceries", g_item, "GROCERY")
                created_groceries.append(g_item)

        notif = {
            "id": f"not-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": "Tara Confirmed Action",
            "message": f"{members_by_id[assignee_id]['name']} was assigned: {created_task['title']}",
            "type": "coordination",
            "read": False,
            "channel": "In-App",
            "createdAt": "Just now",
        }
        repo.put_entity("notifications", notif, "NOTIFICATION")
        dispatch_notification_fn(household_id, notif["title"], notif["message"], "SNS", config)

        return 200, {
            "applied": True,
            "actionType": action_type,
            "createdTask": created_task,
            "createdGroceries": created_groceries,
            "notification": notif,
            "taraExpression": "celebrating",
            "message": f"Look at us getting organised, {nick}! Added '{created_task['title']}' for {members_by_id[assignee_id]['name']}.",
        }

    if action_type == "update_task":
        task_id = action.get("taskId")
        existing = next((t for t in bundle.get("tasks", []) if t.get("id") == task_id), None)
        if not existing:
            return 404, {"error": "Revalidation failed: that task no longer exists in this household."}
        if existing.get("assignedToId") != viewer.get("id") and not has_permission(viewer.get("role", ""), "assign_any_task"):
            return 403, {"error": "Access denied: you cannot update another member's task."}
        if action.get("status") == "Completed" and not has_permission(viewer.get("role", ""), "complete_task"):
            return 403, {"error": "Access denied: you cannot complete this task."}
        updated = dict(existing)
        if action.get("assignedToId"):
            assignee_id, err = _validate_target_member(action.get("assignedToId"))
            if err or not assignee_id:
                return 403 if "denied" in (err or "").lower() else 400, {"error": err}
            updated["assignedToId"] = assignee_id
            updated["accepted"] = assignee_id == viewer["id"]
        if action.get("status") in ("Pending", "Completed"):
            updated["status"] = action["status"]
        if action.get("dueDate"):
            updated["dueDate"] = action["dueDate"]
        if action.get("priority") in ("High", "Medium", "Low"):
            updated["priority"] = action["priority"]
        repo.put_entity("tasks", updated, "TASK")
        return 200, {
            "applied": True,
            "actionType": action_type,
            "updatedTask": updated,
            "taraExpression": "celebrating",
            "message": f"Updated '{updated['title']}', {nick}!",
        }

    if action_type == "reschedule_event":
        event_id = action.get("eventId")
        existing_ev = next((e for e in bundle.get("events", []) if e.get("id") == event_id), None)
        if not existing_ev:
            return 404, {"error": "Revalidation failed: that calendar event no longer exists."}
        if existing_ev.get("memberId") != viewer["id"] and not has_permission(viewer.get("role", ""), "edit_any_event"):
            return 403, {"error": "Access denied: you cannot reschedule another member's event."}
        next_date = str(action.get("date") or existing_ev.get("date"))
        next_start = str(action.get("startTime") or existing_ev.get("startTime"))
        next_end = str(action.get("endTime") or existing_ev.get("endTime"))
        try:
            datetime.strptime(next_date, "%Y-%m-%d")
            parsed_start = datetime.strptime(next_start, "%H:%M")
            parsed_end = datetime.strptime(next_end, "%H:%M")
        except ValueError:
            return 400, {"error": "The proposed date or time is invalid."}
        if parsed_end <= parsed_start:
            return 400, {"error": "The event end time must be after its start time."}
        conflicts = detect_conflicts_fn(
            bundle.get("events", []),
            existing_ev.get("assignedToId") or existing_ev.get("memberId"),
            next_date,
            next_start,
            next_end,
            travel_buffer_mins=15,
            personal_schedules=bundle.get("personalSchedules", []),
            exclude_event_id=event_id,
        )
        if conflicts and not action.get("allowConflictOverride"):
            return 409, {
                "error": f"Revalidation detected a new conflict at {next_start} on {next_date}: {conflicts[0]['reason']}",
                "conflicts": conflicts,
            }
        updated_ev = {
            **existing_ev,
            "date": next_date,
            "startTime": next_start,
            "endTime": next_end,
        }
        repo.put_entity("events", updated_ev, "EVENT")
        return 200, {
            "applied": True,
            "actionType": action_type,
            "updatedEvent": updated_ev,
            "taraExpression": "celebrating",
            "message": f"Rescheduled '{updated_ev['title']}' to {next_date} at {next_start}, {nick}.",
        }

    if action_type == "create_event":
        if not has_permission(viewer.get("role", ""), "create_event"):
            return 403, {"error": "Access denied: cannot create calendar events."}
        title = sanitize_untrusted_text(action.get("title", ""), 140)
        if not title:
            return 400, {"error": "An event title is required."}
        date_val = str(action.get("date") or datetime.now().strftime("%Y-%m-%d"))
        start_val = str(action.get("startTime") or "17:30")
        end_val = str(action.get("endTime") or "18:30")
        try:
            datetime.strptime(date_val, "%Y-%m-%d")
            parsed_start = datetime.strptime(start_val, "%H:%M")
            parsed_end = datetime.strptime(end_val, "%H:%M")
        except ValueError:
            return 400, {"error": "The proposed date or time is invalid."}
        if parsed_end <= parsed_start:
            return 400, {"error": "The event end time must be after its start time."}
        target_member, member_error = _validate_target_member(action.get("memberId"))
        if member_error or not target_member:
            return 403 if "denied" in (member_error or "").lower() else 400, {"error": member_error}
        conflicts = detect_conflicts_fn(
            bundle.get("events", []),
            target_member,
            date_val,
            start_val,
            end_val,
            travel_buffer_mins=15,
            personal_schedules=bundle.get("personalSchedules", []),
        )
        if conflicts and not action.get("allowConflictOverride"):
            return 409, {"error": "Revalidation found a schedule conflict. Review another time before confirming.", "conflicts": conflicts}
        new_ev = {
            "id": f"evt-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": title,
            "memberId": target_member,
            "assignedToId": action.get("assignedToId") or target_member,
            "date": date_val,
            "startTime": start_val,
            "endTime": end_val,
            "category": action.get("category") or "Family",
            "location": sanitize_untrusted_text(action.get("location") or "", 100),
            "recurrence": action.get("recurrence") or "none",
            "reminderMinutes": 30,
            "visibility": "full",
            "status": "Confirmed",
        }
        repo.put_entity("events", new_ev, "EVENT")
        return 200, {
            "applied": True,
            "actionType": action_type,
            "createdEvent": new_ev,
            "conflicts": conflicts,
            "taraExpression": "celebrating",
            "message": f"Added '{new_ev['title']}' to the household calendar on {date_val}, {nick}!",
        }

    if action_type in ("add_groceries", "add_grocery"):
        if not has_permission(viewer.get("role", ""), "manage_groceries"):
            return 403, {"error": "Access denied: cannot modify household groceries."}
        raw_names = action.get("groceries")
        names = raw_names[:10] if isinstance(raw_names, list) else ([action.get("title")] if action.get("title") else [])
        created: List[Dict[str, Any]] = []
        for raw_name in names[:10]:
            cleaned_name = sanitize_untrusted_text(str(raw_name), 60)
            if not cleaned_name:
                continue
            item = {
                "id": f"gro-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "name": cleaned_name,
                "quantity": "1",
                "unit": "pack",
                "category": action.get("category") or "Other",
                "priority": "Medium",
                "purchased": False,
                "recurring": False,
                "assignedToId": action.get("assignedToId"),
                "addedById": viewer["id"],
                "createdById": viewer["id"],
                "createdAt": now_iso,
                "updatedAt": now_iso,
            }
            repo.put_entity("groceries", item, "GROCERY")
            created.append(item)
        return 200, {
            "applied": True,
            "actionType": action_type,
            "createdGroceries": created,
            "taraExpression": "celebrating",
            "message": f"Added {len(created)} item(s) to your shared grocery list, {nick}!",
        }

    if action_type in ("create_festive_plan", "create_event_plan"):
        if not has_permission(viewer.get("role", ""), "create_event"):
            return 403, {"error": "Access denied: cannot create household plans."}
        title = sanitize_untrusted_text(action.get("title", "Household Event"), 140)
        plan_date = str(action.get("date") or datetime.now().strftime("%Y-%m-%d"))
        plan_start = str(action.get("startTime") or "18:00")
        plan_end = str(action.get("endTime") or "21:00")
        try:
            datetime.strptime(plan_date, "%Y-%m-%d")
            parsed_plan_start = datetime.strptime(plan_start, "%H:%M")
            parsed_plan_end = datetime.strptime(plan_end, "%H:%M")
        except ValueError:
            return 400, {"error": "The proposed plan date or time is invalid."}
        if parsed_plan_end <= parsed_plan_start:
            return 400, {"error": "The plan end time must be after its start time."}
        plan_conflicts = detect_conflicts_fn(
            bundle.get("events", []), viewer["id"], plan_date, plan_start, plan_end,
            travel_buffer_mins=15, personal_schedules=bundle.get("personalSchedules", []),
        )
        if plan_conflicts and not action.get("allowConflictOverride"):
            return 409, {"error": "Revalidation found a schedule conflict for this household plan.", "conflicts": plan_conflicts}
        ev = {
            "id": f"evt-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": title,
            "memberId": viewer["id"],
            "assignedToId": action.get("assignedToId") or viewer["id"],
            "date": plan_date,
            "startTime": plan_start,
            "endTime": plan_end,
            "category": "Festival",
            "location": "Home",
            "recurrence": "none",
            "reminderMinutes": 60,
            "visibility": "full",
            "status": "Planning",
        }
        repo.put_entity("events", ev, "EVENT")
        created_tasks = []
        for t in (action.get("tasks") or [])[:6]:
            target_id = t.get("suggestedAssigneeId") or viewer["id"]
            if target_id not in members_by_id:
                target_id = viewer["id"]
            if target_id != viewer["id"] and not has_permission(viewer.get("role", ""), "assign_any_task"):
                target_id = viewer["id"]
            task_obj = {
                "id": f"tsk-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "title": sanitize_untrusted_text(t.get("title", ""), 140) or f"Help with {title}",
                "assignedToId": target_id,
                "createdById": viewer["id"],
                "dueDate": plan_date,
                "priority": "Medium",
                "category": "Celebration",
                "status": "Pending",
                "accepted": target_id == viewer["id"],
            }
            repo.put_entity("tasks", task_obj, "TASK")
            created_tasks.append(task_obj)
        created_groceries = []
        for g in (action.get("groceries") or [])[:6]:
            g_name = sanitize_untrusted_text(str(g), 60)
            if not g_name:
                continue
            g_obj = {
                "id": f"gro-{uuid.uuid4().hex[:8]}",
                "householdId": household_id,
                "name": g_name,
                "quantity": "1",
                "unit": "pack",
                "category": "Festive",
                "priority": "Medium",
                "purchased": False,
                "recurring": False,
                "assignedToId": None,
                "addedById": viewer["id"],
                "createdById": viewer["id"],
                "createdAt": now_iso,
                "updatedAt": now_iso,
            }
            repo.put_entity("groceries", g_obj, "GROCERY")
            created_groceries.append(g_obj)
        return 200, {
            "applied": True,
            "actionType": action_type,
            "createdEvent": ev,
            "createdTasks": created_tasks,
            "createdGroceries": created_groceries,
            "taraExpression": "celebrating",
            "message": f"All set for '{title}', {nick}! Created the calendar event, {len(created_tasks)} task(s), and {len(created_groceries)} grocery item(s).",
        }

    if action_type == "save_memory":
        scope = "household" if action.get("memoryScope") == "household" else "personal"
        if scope == "household" and not has_permission(viewer.get("role", ""), "manage_household"):
            return 403, {"error": "You do not have permission to save shared household memories."}
        content = str(action.get("memoryContent") or action.get("title") or "").strip()
        existing_pool = (household_memories or []) if scope == "household" else (user_memories or [])
        rec, _, err = upsert_memory(
            existing_pool,
            scope=scope,
            content=content,
            user_key=user_key,
            household_id=household_id,
            member_id=viewer["id"],
            member_name=viewer.get("name", "Member"),
            fact_status="confirmed",
            source="confirmed_inference",
            confidence=1.0,
        )
        if err or not rec:
            return 400, {"error": err or "Could not save memory."}
        if scope == "household":
            repo.put_household_memory(household_id, rec)
        elif user_key:
            repo.put_user_memory(user_key, rec)
        return 200, {
            "applied": True,
            "actionType": action_type,
            "savedMemory": rec,
            "taraExpression": "celebrating",
            "message": f"Saved that to your {scope} memory, {nick}!",
        }

    return 400, {"error": f"Unsupported action type: {action_type}."}
