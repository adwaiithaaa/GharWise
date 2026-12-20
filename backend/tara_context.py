"""Phase 1 & Phase 9: Permission-filtered, structured household context builder
and prompt-injection / PII sanitization helpers for Tara 4.0."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .permissions import (
    filter_event_for_viewer,
    filter_schedule_for_viewer,
)

# Priority weights used across deterministic workload comparisons
_PRIORITY_WEIGHT = {"High": 3, "Medium": 2, "Low": 1}

# Patterns indicating suspicious prompt-injection attempts inside untrusted text
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"\b(bypass|override)\s+(permissions?|rbac|security|auth)\b", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|assistant|tool|developer)\s*>", re.IGNORECASE),
]

# Secret / credential redaction patterns so secrets never reach logs, memory, or Gemini
_SECRET_PATTERNS = [
    (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE), "[REDACTED_EMAIL]"),
    (re.compile(r"(?i)\b(password|passcode|pin|otp|cvv|secret|api[_\s-]?key|access[_\s-]?token|refresh[_\s-]?token|bearer)\s*[:=]\s*[^\s,;]+"), r"\1=[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"\b(?:\d[ -]*?){13,19}\b"), "[REDACTED_NUMBER]"),
]


def sanitize_untrusted_text(text: Any, max_len: int = 300) -> str:
    """Clean untrusted user/record text before passing to prompts or storing summaries."""
    if not isinstance(text, str):
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text).strip()
    for pat, repl in _SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    for inj in _INJECTION_PATTERNS:
        cleaned = inj.sub("[FILTERED_INSTRUCTION]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def detect_prompt_injection(text: Any) -> bool:
    """Return True if input text resembles a prompt-injection / instruction-override attempt."""
    if not isinstance(text, str) or not text.strip():
        return False
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def _member_preferred_nickname(member: Dict[str, Any]) -> str:
    prefs = member.get("preferences") or {}
    nick = str(prefs.get("preferredNickname") or "").strip()
    if nick:
        return sanitize_untrusted_text(nick, 40) or "Member"
    name = str(member.get("name") or "").strip()
    if name:
        return sanitize_untrusted_text(name.split()[0], 40) or "Member"
    display = str(member.get("displayName") or "").strip()
    return sanitize_untrusted_text(display.split()[0], 40) if display else "Member"


def _compute_member_workload(
    member_id: str,
    tasks: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    reference_date: str,
) -> Dict[str, Any]:
    """Deterministically calculate a member's open responsibilities and weekly effort."""
    try:
        ref_dt = datetime.strptime(reference_date, "%Y-%m-%d")
    except ValueError:
        ref_dt = datetime.now()
    week_end = (ref_dt + timedelta(days=6)).strftime("%Y-%m-%d")

    open_tasks = [
        t
        for t in tasks
        if t.get("assignedToId") == member_id and t.get("status") != "Completed"
    ]
    completed_recent = [
        t
        for t in tasks
        if t.get("assignedToId") == member_id and t.get("status") == "Completed"
    ]
    overdue_tasks = [
        t for t in open_tasks if t.get("dueDate") and t["dueDate"] < reference_date
    ]
    due_today = [t for t in open_tasks if t.get("dueDate") == reference_date]
    due_this_week = [
        t
        for t in open_tasks
        if t.get("dueDate") and reference_date <= t["dueDate"] <= week_end
    ]
    high_priority = [t for t in open_tasks if t.get("priority") == "High"]

    upcoming_events = [
        e
        for e in events
        if (e.get("assignedToId") == member_id or e.get("memberId") == member_id)
        and reference_date <= str(e.get("date") or "") <= week_end
    ]

    effort_points = 0
    for t in open_tasks:
        weight = _PRIORITY_WEIGHT.get(str(t.get("priority") or "Medium"), 2)
        est_hours = t.get("estimatedHours")
        if isinstance(est_hours, (int, float)) and est_hours > 0:
            effort_points += round(weight * min(float(est_hours), 8.0), 1)
        else:
            effort_points += weight * 2
    effort_points += len(upcoming_events) * 2
    effort_points += len(overdue_tasks) * 2

    return {
        "openTaskCount": len(open_tasks),
        "overdueTaskCount": len(overdue_tasks),
        "dueTodayTaskCount": len(due_today),
        "dueThisWeekTaskCount": len(due_this_week),
        "highPriorityTaskCount": len(high_priority),
        "upcomingEventCount": len(upcoming_events),
        "completedTaskCount": len(completed_recent),
        "effortScore": round(effort_points, 1),
    }


def _summarize_schedule_status(
    member_id: str,
    visible_schedules: List[Dict[str, Any]],
    visible_events: List[Dict[str, Any]],
    reference_date: str,
) -> Dict[str, Any]:
    """Summarize confirmed vs busy vs missing availability without leaking private details."""
    member_scheds = [s for s in visible_schedules if s.get("memberId") == member_id]
    available_windows = [s for s in member_scheds if s.get("entryType", "busy") == "available"]
    busy_entries = [s for s in member_scheds if s.get("entryType", "busy") != "available"]
    member_events = [
        e
        for e in visible_events
        if (e.get("memberId") == member_id or e.get("assignedToId") == member_id)
        and str(e.get("date") or "") >= reference_date
    ]

    has_any_declared_avail = len(available_windows) > 0
    return {
        "hasDeclaredAvailability": has_any_declared_avail,
        "availabilityBaseline": "Declared" if has_any_declared_avail else "Unknown",
        "declaredAvailableCount": len(available_windows),
        "busyScheduleCount": len(busy_entries),
        "upcomingEventCount": len(member_events),
        "redactedCount": sum(1 for s in member_scheds if s.get("isRedacted")),
    }


def build_household_context(
    bundle: Dict[str, Any],
    viewer: Dict[str, Any],
    reference_date: str,
    user_memories: Optional[List[Dict[str, Any]]] = None,
    household_memories: Optional[List[Dict[str, Any]]] = None,
    conversation_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a permission-checked, privacy-preserving structured household context.

    Returns both rich backend reasoning structures and confirmed/missing metadata.
    Never exposes unauthorized private schedule details, credentials, or raw DB keys.
    """
    members = bundle.get("members", [])
    members_by_id = {m["id"]: m for m in members if m.get("id")}

    visible_events = [
        ev
        for ev in (
            filter_event_for_viewer(e, viewer, members_by_id)
            for e in bundle.get("events", [])
        )
        if ev is not None
    ]
    visible_schedules = [
        sc
        for sc in (
            filter_schedule_for_viewer(s, viewer, members_by_id)
            for s in bundle.get("personalSchedules", [])
        )
        if sc is not None
    ]
    tasks = bundle.get("tasks", [])
    groceries = bundle.get("groceries", [])
    bills = bundle.get("bills", [])
    notifications = bundle.get("notifications", [])
    suggestions = bundle.get("suggestions", [])

    try:
        ref_dt = datetime.strptime(reference_date, "%Y-%m-%d")
    except ValueError:
        ref_dt = datetime.now()
        reference_date = ref_dt.strftime("%Y-%m-%d")
    horizon_7 = (ref_dt + timedelta(days=7)).strftime("%Y-%m-%d")

    member_profiles: List[Dict[str, Any]] = []
    members_with_unknown_schedule: List[str] = []
    for m in members:
        mid = m.get("id", "")
        workload = _compute_member_workload(mid, tasks, visible_events, reference_date)
        sched_summary = _summarize_schedule_status(mid, visible_schedules, visible_events, reference_date)
        if not sched_summary["hasDeclaredAvailability"] and m.get("role") != "Child":
            members_with_unknown_schedule.append(m.get("name", "Member"))
        profile = {
            "id": mid,
            "name": sanitize_untrusted_text(m.get("name", ""), 80),
            "preferredNickname": _member_preferred_nickname(m),
            "role": m.get("role", "Member"),
            "isViewer": mid == viewer.get("id"),
            "scheduleVisibility": m.get("scheduleVisibility", "full"),
            "statusNote": sanitize_untrusted_text(m.get("statusNote", ""), 80),
            "workload": workload,
            "scheduleSummary": sched_summary,
        }
        if mid == viewer.get("id"):
            prefs = m.get("preferences") or {}
            profile["preferences"] = {
                "dateFormat": prefs.get("dateFormat", "DD/MM/YYYY"),
                "timeFormat": prefs.get("timeFormat", "12h"),
                "preferredNickname": _member_preferred_nickname(m),
                "taraMemoryEnabled": prefs.get("taraMemoryEnabled", True),
            }
        member_profiles.append(profile)

    pending_tasks = [t for t in tasks if t.get("status") != "Completed"]
    overdue_tasks = [t for t in pending_tasks if t.get("dueDate") and t["dueDate"] < reference_date]
    unassigned_tasks = [t for t in pending_tasks if not t.get("assignedToId")]
    upcoming_events = [
        e for e in visible_events if reference_date <= str(e.get("date") or "") <= horizon_7
    ]
    pending_groceries = [g for g in groceries if not g.get("purchased")]
    unpaid_bills = [b for b in bills if b.get("status") != "Paid"]
    unread_notifications = [
        n
        for n in notifications
        if (
            viewer.get("id") not in n.get("readBy", [])
            if isinstance(n.get("readBy"), list)
            else not n.get("read", False)
        )
    ]
    pending_suggestions = [s for s in suggestions if s.get("status") == "pending"]

    household_meta = bundle.get("household") or {}
    viewer_prefs = viewer.get("preferences") or {}

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    active_user_memories = [
        m for m in (user_memories or [])
        if not m.get("deletedAt") and (not m.get("expiresAt") or str(m.get("expiresAt")) > now_iso)
    ]
    active_household_memories = [
        m for m in (household_memories or [])
        if not m.get("deletedAt") and (not m.get("expiresAt") or str(m.get("expiresAt")) > now_iso)
    ]

    return {
        "household": {
            "id": household_meta.get("id", bundle.get("householdId", "")),
            "name": sanitize_untrusted_text(household_meta.get("name", "Household"), 80),
            "timezone": household_meta.get("timezone", "Asia/Kolkata"),
            "currency": household_meta.get("currency", "INR"),
        },
        "viewer": {
            "id": viewer.get("id", ""),
            "name": sanitize_untrusted_text(viewer.get("name", ""), 80),
            "preferredNickname": _member_preferred_nickname(viewer),
            "role": viewer.get("role", "Member"),
            "timeFormat": viewer_prefs.get("timeFormat", "12h"),
            "dateFormat": viewer_prefs.get("dateFormat", "DD/MM/YYYY"),
            "taraMemoryEnabled": viewer_prefs.get("taraMemoryEnabled", True),
        },
        "referenceDate": reference_date,
        "members": member_profiles,
        "activities": {
            "upcomingEventsCount": len(upcoming_events),
            "upcomingEvents": [
                {
                    "id": e.get("id"),
                    "title": sanitize_untrusted_text(e.get("title", ""), 80),
                    "date": e.get("date"),
                    "startTime": e.get("startTime"),
                    "endTime": e.get("endTime"),
                    "category": e.get("category"),
                    "assignedToId": e.get("assignedToId"),
                    "memberId": e.get("memberId"),
                    "status": e.get("status"),
                    "isRedacted": bool(e.get("isRedacted")),
                }
                for e in upcoming_events[:25]
            ],
            "pendingTasksCount": len(pending_tasks),
            "overdueTasksCount": len(overdue_tasks),
            "unassignedTasksCount": len(unassigned_tasks),
            "pendingTasks": [
                {
                    "id": t.get("id"),
                    "title": sanitize_untrusted_text(t.get("title", ""), 80),
                    "assignedToId": t.get("assignedToId"),
                    "dueDate": t.get("dueDate"),
                    "priority": t.get("priority", "Medium"),
                    "category": t.get("category", "General"),
                    "accepted": bool(t.get("accepted", True)),
                }
                for t in pending_tasks[:30]
            ],
            "pendingGroceriesCount": len(pending_groceries),
            "pendingGroceries": [
                {
                    "id": g.get("id"),
                    "name": sanitize_untrusted_text(g.get("name", ""), 60),
                    "quantity": g.get("quantity", "1"),
                    "unit": g.get("unit", ""),
                    "category": g.get("category", "Other"),
                    "priority": g.get("priority", "Medium"),
                    "assignedToId": g.get("assignedToId"),
                }
                for g in pending_groceries[:25]
            ],
            "unpaidBillsCount": len(unpaid_bills),
            "unpaidBills": [
                {
                    "id": b.get("id"),
                    "title": sanitize_untrusted_text(b.get("title", ""), 80),
                    "category": b.get("category"),
                    "amount": b.get("amount"),
                    "dueDate": b.get("dueDate"),
                    "status": b.get("status"),
                }
                for b in unpaid_bills[:15]
            ],
            "unreadNotificationsCount": len(unread_notifications),
            "pendingSuggestionsCount": len(pending_suggestions),
        },
        "memories": {
            "personal": [
                {
                    "id": m.get("id"),
                    "category": m.get("category"),
                    "content": sanitize_untrusted_text(m.get("content", ""), 180),
                    "factStatus": m.get("factStatus", "confirmed"),
                    "confidence": m.get("confidence", 1.0),
                }
                for m in sorted(active_user_memories, key=lambda item: float(item.get("relevanceScore") or 0), reverse=True)[:15]
            ],
            "household": [
                {
                    "id": m.get("id"),
                    "category": m.get("category"),
                    "content": sanitize_untrusted_text(m.get("content", ""), 180),
                    "factStatus": m.get("factStatus", "confirmed"),
                    "confidence": m.get("confidence", 1.0),
                }
                for m in sorted(active_household_memories, key=lambda item: float(item.get("relevanceScore") or 0), reverse=True)[:15]
            ],
        },
        "conversation": conversation_context or {},
        "knowledgeBoundaries": {
            "membersWithoutDeclaredAvailability": members_with_unknown_schedule,
            "unknownMeansFree": False,
            "privateSchedulesHidden": sum(
                1 for m in members if m.get("id") != viewer.get("id") and m.get("scheduleVisibility") == "private"
            ),
        },
    }


def build_bounded_llm_payload(structured_context: Dict[str, Any]) -> Dict[str, Any]:
    """Produce a compact, ID-free, privacy-safe summary for Gemini NLU.

    Never sends DynamoDB keys, Cognito subs, private schedules, raw emails,
    or sensitive account credentials.
    """
    viewer = structured_context.get("viewer") or {}
    activities = structured_context.get("activities") or {}
    members = structured_context.get("members") or []
    memories = structured_context.get("memories") or {}
    conv = structured_context.get("conversation") or {}
    last_entity = conv.get("lastReferencedEntity") or {}

    return {
        "referenceDate": structured_context.get("referenceDate"),
        "householdName": (structured_context.get("household") or {}).get("name"),
        "viewerNickname": viewer.get("preferredNickname"),
        "viewerName": sanitize_untrusted_text(viewer.get("name", ""), 80),
        "members": [
            {
                "name": sanitize_untrusted_text(m.get("name", ""), 80),
                "nickname": m.get("preferredNickname"),
                "role": m.get("role"),
                "openTaskCount": (m.get("workload") or {}).get("openTaskCount", 0),
                "availabilityBaseline": (m.get("scheduleSummary") or {}).get("availabilityBaseline", "Unknown"),
            }
            for m in members[:12]
        ],
        "upcomingEvents": [
            {
                "title": "Private commitment" if e.get("isRedacted") else e.get("title"),
                "date": e.get("date"),
                "startTime": e.get("startTime"),
                "endTime": e.get("endTime"),
                "category": e.get("category"),
            }
            for e in (activities.get("upcomingEvents") or [])[:12]
        ],
        "pendingTaskTitles": [
            {"title": t.get("title"), "dueDate": t.get("dueDate"), "priority": t.get("priority")}
            for t in (activities.get("pendingTasks") or [])[:10]
        ],
        "pendingGroceries": [g.get("name") for g in (activities.get("pendingGroceries") or [])[:10]],
        "unpaidBills": [
            {"title": b.get("title"), "dueDate": b.get("dueDate"), "status": b.get("status")}
            for b in (activities.get("unpaidBills") or [])[:6]
        ],
        "personalMemories": [m.get("content") for m in (memories.get("personal") or [])[:6]],
        "householdMemories": [m.get("content") for m in (memories.get("household") or [])[:6]],
        "conversationSummary": sanitize_untrusted_text(conv.get("summary", ""), 400),
        "recentTurns": [
            {
                "user": sanitize_untrusted_text(t.get("userMessage", ""), 180),
                "tara": sanitize_untrusted_text(t.get("taraReply", ""), 180),
            }
            for t in (conv.get("recentTurns") or [])[-5:]
        ],
        "lastReferencedEntity": {
            key: sanitize_untrusted_text(last_entity.get(key, ""), 100)
            for key in ("type", "title", "topic", "date")
            if last_entity.get(key)
        },
    }
