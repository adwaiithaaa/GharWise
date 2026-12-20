"""Phase 2 & Phase 8: Tara's multi-layered memory system (individual, household,
and conversational memory) with lifecycle, safety filtering, deduplication,
relevance scoring, and bounded retention."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from .tara_context import detect_prompt_injection, sanitize_untrusted_text

VALID_SCOPES = {"personal", "household"}
VALID_PERSONAL_CATEGORIES = {
    "preference",
    "routine",
    "communication_style",
    "task_preference",
    "planning_habit",
    "fact",
}
VALID_HOUSEHOLD_CATEGORIES = {
    "routine",
    "shopping_pattern",
    "responsibility_rule",
    "family_activity",
    "preference",
    "fact",
}
VALID_FACT_STATUS = {"confirmed", "inferred"}

_SENSITIVE_MEMORY_PATTERNS = [
    re.compile(r"\b(password|passcode|pin\s*code|secret\s*key|api\s*key|access\s*token|refresh\s*token|jwt|otp)\b", re.IGNORECASE),
    re.compile(r"\b(cvv|credit\s*card|debit\s*card|card\s*number|bank\s*account|routing\s*number|ifsc|iban|swift)\b", re.IGNORECASE),
    re.compile(r"\b(ssn|social\s*security|aadhaar|pan\s*number|passport\s*number|driver'?s\s*licen[cs]e)\b", re.IGNORECASE),
    re.compile(r"\b(diagnosis|prescription|medication\s*dosage|medical\s*record|blood\s*test|lab\s*result|hiv|cancer|psychiatr\w+)\b", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b"),
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
]

_AMBIGUOUS_HINTS = [
    re.compile(r"\b(maybe|sometimes|might|probably|i\s+guess|not\s+sure|usually)\b", re.IGNORECASE),
]

_MAX_MEMORY_LEN = 260
_DEFAULT_CONVERSATION_TTL_DAYS = 30
_MAX_RECENT_TURNS = 8


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _expires_iso(days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat().replace("+00:00", "Z")


def resolve_user_key(viewer: Dict[str, Any], is_aws_enabled: bool = False) -> str:
    """Canonical owner key for private user memories and private conversations."""
    sub = str(viewer.get("cognitoSub") or "").strip()
    if sub:
        return sub
    if is_aws_enabled:
        return ""
    return str(viewer.get("id") or "").strip()


def normalize_memory_key(content: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", content.lower())
    stop = {"i", "we", "my", "our", "the", "a", "an", "that", "to", "for", "on", "in", "is", "are", "prefer", "prefers", "like", "likes"}
    filtered = [t for t in tokens if t not in stop]
    if not filtered:
        filtered = tokens
    return "-".join(filtered[:8])[:80]


def _token_overlap(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]+", a.lower()))
    tb = set(re.findall(r"[a-z0-9]+", b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def check_memory_safety(content: str) -> Optional[str]:
    """Return an error reason if content must never be stored in Tara memory."""
    if not isinstance(content, str) or not content.strip():
        return "Memory content cannot be empty."
    if len(content.strip()) > _MAX_MEMORY_LEN:
        return f"Memory content must be {_MAX_MEMORY_LEN} characters or fewer."
    if detect_prompt_injection(content):
        return "Instruction-like text cannot be saved as memory."
    for pat in _SENSITIVE_MEMORY_PATTERNS:
        if pat.search(content):
            return (
                "For your privacy and security, Tara does not store passwords, tokens, "
                "financial credentials, government IDs, or sensitive medical records."
            )
    return None


def _is_expired(item: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    exp = item.get("expiresAt")
    if not exp:
        return False
    try:
        dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt <= (now or datetime.now(timezone.utc))
    except (TypeError, ValueError):
        return False


def filter_active_memories(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    active = [m for m in items if not _is_expired(m, now)]
    active.sort(
        key=lambda m: (
            float(m.get("relevanceScore") or 0.5),
            str(m.get("updatedAt") or ""),
        ),
        reverse=True,
    )
    return active


def infer_memory_category(content: str, scope: str) -> str:
    low = content.lower()
    if scope == "household":
        if any(w in low for w in ("grocery", "groceries", "shop", "shopping", "milk", "vegetables", "market")):
            return "shopping_pattern"
        if any(w in low for w in ("rule", "always", "never", "chore", "pickup", "dropoff", "assign")):
            return "responsibility_rule"
        if any(w in low for w in ("dinner", "movie", "temple", "sunday", "weekend", "family")):
            return "family_activity"
        return "routine"
    if any(w in low for w in ("concise", "brief", "short", "detail", "tone", "casual", "formal", "call me")):
        return "communication_style"
    if any(w in low for w in ("task", "chore", "errand", "grocery", "shopping", "morning", "evening", "weekend", "saturday", "sunday")):
        return "task_preference"
    if any(w in low for w in ("24-hour", "12-hour", "format", "remind", "calendar", "plan")):
        return "planning_habit"
    if any(w in low for w in ("every ", "weekday", "usually", "routine")):
        return "routine"
    return "preference"


def upsert_memory(
    existing_items: List[Dict[str, Any]],
    *,
    scope: str,
    content: str,
    user_key: str,
    household_id: str,
    member_id: str,
    member_name: str,
    category: Optional[str] = None,
    fact_status: str = "confirmed",
    source: str = "explicit_user",
    confidence: float = 1.0,
    expires_days: Optional[int] = None,
) -> Tuple[Optional[Dict[str, Any]], bool, Optional[str]]:
    """Validate, deduplicate, and construct/update a memory record.

    Returns (memory_record, updated_existing, error_message).
    """
    if scope not in VALID_SCOPES:
        return None, False, "Memory scope must be 'personal' or 'household'."
    cleaned = sanitize_untrusted_text(content, _MAX_MEMORY_LEN)
    safety_err = check_memory_safety(cleaned)
    if safety_err:
        return None, False, safety_err

    valid_cats = VALID_HOUSEHOLD_CATEGORIES if scope == "household" else VALID_PERSONAL_CATEGORIES
    resolved_cat = category if category in valid_cats else infer_memory_category(cleaned, scope)
    resolved_status = fact_status if fact_status in VALID_FACT_STATUS else "confirmed"
    norm_key = normalize_memory_key(cleaned)
    now = _now_iso()

    duplicate: Optional[Dict[str, Any]] = None
    for item in filter_active_memories(existing_items):
        if item.get("normalizedKey") == norm_key or _token_overlap(str(item.get("content") or ""), cleaned) >= 0.72:
            duplicate = item
            break

    if duplicate:
        updated = dict(duplicate)
        updated["content"] = cleaned
        updated["category"] = resolved_cat
        updated["normalizedKey"] = norm_key
        updated["factStatus"] = "confirmed" if resolved_status == "confirmed" else updated.get("factStatus", "inferred")
        updated["source"] = source or updated.get("source", "explicit_user")
        updated["confidence"] = round(max(float(updated.get("confidence") or 0.7), min(1.0, float(confidence))), 2)
        updated["relevanceScore"] = round(min(1.0, float(updated.get("relevanceScore") or 0.7) + 0.1), 2)
        updated["updatedAt"] = now
        updated["lastUsedAt"] = now
        if expires_days:
            updated["expiresAt"] = _expires_iso(expires_days)
        return updated, True, None

    record: Dict[str, Any] = {
        "id": f"memry-{uuid.uuid4().hex[:10]}",
        "scope": scope,
        "category": resolved_cat,
        "content": cleaned,
        "normalizedKey": norm_key,
        "factStatus": resolved_status,
        "source": source,
        "confidence": round(max(0.1, min(1.0, float(confidence))), 2),
        "relevanceScore": 0.9 if resolved_status == "confirmed" else 0.6,
        "createdAt": now,
        "updatedAt": now,
        "lastUsedAt": now,
    }
    if scope == "personal":
        record["userKey"] = user_key
        record["ownerMemberId"] = member_id
        record["householdId"] = household_id
    else:
        record["householdId"] = household_id
        record["createdByMemberId"] = member_id
        record["createdByName"] = member_name
    if expires_days:
        record["expiresAt"] = _expires_iso(expires_days)
    return record, False, None


def detect_memory_command(instruction: str) -> Optional[Dict[str, Any]]:
    """Detect explicit conversational memory commands (review, remember, forget)."""
    text = instruction.strip()
    low = text.lower()

    # 1. Review household routines/memories
    if re.search(r"(what|show|list)\s+(household\s+)?(routines?|memories|rules)\s+(have you|do you)\s+remember", low) or re.search(
        r"what\s+do\s+you\s+remember\s+about\s+(the\s+|our\s+)?(household|family)", low
    ):
        return {"command": "review_household"}

    # 2. Review personal memories
    if re.search(r"what\s+do\s+you\s+remember\s+about\s+me", low) or re.search(
        r"(show|list)\s+(my\s+)?(personal\s+)?memor(y|ies)", low
    ):
        return {"command": "review_personal"}

    # 3. Explicit forget / don't remember
    if re.search(r"\b(don'?t|do not|stop)\s+remember(ing)?\s+(this|that)\b", low):
        return {"command": "forget_last", "query": ""}

    forget_match = re.match(
        r"^(?:please\s+)?(?:forget|remove|delete)\s+(?:my\s+|that\s+|the\s+memory\s+(?:about|of|that)\s+)?(.+)$",
        text,
        re.IGNORECASE,
    )
    if forget_match:
        target = forget_match.group(1).strip().rstrip(".!?")
        scope = "household" if any(k in low for k in ("household", "family routine", "our routine")) else "personal"
        return {"command": "forget_query", "query": target, "scope": scope}

    # 4. Explicit remember command
    remember_match = re.match(
        r"^(?:please\s+)?remember\s+(?:this(?:\s+household\s+routine)?\s*[:,-]?\s*|that\s+)(.+)$",
        text,
        re.IGNORECASE,
    )
    if remember_match:
        fact = remember_match.group(1).strip().rstrip(".")
        scope = "household" if any(
            k in low for k in ("household", "family", "everyone", "our routine", "we always", "we usually")
        ) else "personal"
        is_ambiguous = any(p.search(fact) for p in _AMBIGUOUS_HINTS)
        return {
            "command": "remember",
            "content": fact,
            "scope": scope,
            "ambiguous": is_ambiguous,
        }

    return None


def find_matching_memories(memories: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    q_low = query.strip().lower()
    if not q_low:
        return []
    q_tokens = set(re.findall(r"[a-z0-9]+", q_low)) - {"my", "the", "a", "preference", "memory", "routine", "about", "that"}
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for mem in filter_active_memories(memories):
        c_low = str(mem.get("content") or "").lower()
        cat_low = str(mem.get("category") or "").lower()
        overlap = _token_overlap(" ".join(q_tokens) or q_low, c_low)
        contains = 0.65 if (q_low in c_low or (q_tokens and q_tokens <= set(re.findall(r"[a-z0-9]+", c_low)))) else 0.0
        cat_hit = 0.3 if any(t in cat_low for t in q_tokens) else 0.0
        score = max(overlap, contains, cat_hit)
        if score >= 0.25:
            scored.append((score, mem))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored]


def summarize_conversation_turns(
    existing_summary: str,
    older_turns: List[Dict[str, Any]],
) -> str:
    """Compact older turns into a short bounded summary when history grows."""
    snippets: List[str] = []
    if existing_summary:
        snippets.append(existing_summary.strip())
    for turn in older_turns:
        user_txt = sanitize_untrusted_text(turn.get("userMessage", ""), 90)
        intent = str(turn.get("intent") or "")
        entity = turn.get("referencedEntity") or {}
        label = entity.get("title") or entity.get("topic") or ""
        part = f"{user_txt}"
        if label:
            part += f" [{label}]"
        elif intent:
            part += f" ({intent})"
        snippets.append(part)
    joined = " | ".join(s for s in snippets if s)
    if len(joined) > 650:
        joined = joined[-650:]
    return joined


def build_conversation_context(
    conversation: Optional[Dict[str, Any]],
    turns: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Return bounded recent turns + rolling summary + last referenced entity."""
    ordered = sorted(turns, key=lambda t: str(t.get("createdAt") or ""))
    recent = ordered[-_MAX_RECENT_TURNS:]
    older = ordered[:-_MAX_RECENT_TURNS] if len(ordered) > _MAX_RECENT_TURNS else []

    summary = str((conversation or {}).get("summary") or "")
    if older:
        summary = summarize_conversation_turns(summary, older)

    last_entity = dict((conversation or {}).get("lastReferencedEntity") or {})
    for t in reversed(ordered):
        if t.get("referencedEntity"):
            last_entity = dict(t["referencedEntity"])
            break

    return {
        "conversationId": (conversation or {}).get("id", ""),
        "title": (conversation or {}).get("title", "Conversation with Tara"),
        "summary": summary,
        "turnCount": len(ordered),
        "recentTurns": [
            {
                "id": t.get("id"),
                "userMessage": t.get("userMessage", ""),
                "taraReply": t.get("taraReply", ""),
                "intent": t.get("intent", ""),
                "referencedEntity": t.get("referencedEntity"),
                "createdAt": t.get("createdAt"),
            }
            for t in recent
        ],
        "lastReferencedEntity": last_entity,
    }


def new_conversation_record(
    household_id: str,
    user_key: str,
    member_id: str,
    title: str = "New conversation",
) -> Dict[str, Any]:
    now = _now_iso()
    return {
        "id": f"conv-{uuid.uuid4().hex[:10]}",
        "householdId": household_id,
        "userKey": user_key,
        "ownerMemberId": member_id,
        "title": sanitize_untrusted_text(title, 70) or "Conversation with Tara",
        "summary": "",
        "turnCount": 0,
        "lastReferencedEntity": {},
        "createdAt": now,
        "updatedAt": now,
        "expiresAt": _expires_iso(_DEFAULT_CONVERSATION_TTL_DAYS),
    }


def new_conversation_turn(
    conversation_id: str,
    household_id: str,
    user_key: str,
    user_message: str,
    response_payload: Dict[str, Any],
    referenced_entity: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    now = _now_iso()
    return {
        "id": f"turn-{uuid.uuid4().hex[:10]}",
        "conversationId": conversation_id,
        "householdId": household_id,
        "userKey": user_key,
        "userMessage": sanitize_untrusted_text(user_message, 500),
        "taraReply": sanitize_untrusted_text(response_payload.get("reply", ""), 800),
        "intent": str(response_payload.get("intent") or "general_question"),
        "engine": str(response_payload.get("engine") or "deterministic-nlp-fallback"),
        "taraExpression": str(response_payload.get("taraExpression") or "happy"),
        "responsePayload": {
            "engine": str(response_payload.get("engine") or "deterministic-nlp-fallback"),
            "intent": str(response_payload.get("intent") or "general_question"),
            "requiresConfirmation": bool(response_payload.get("requiresConfirmation")),
            "reply": sanitize_untrusted_text(response_payload.get("reply", ""), 800),
            "confirmationPrompt": sanitize_untrusted_text(response_payload.get("confirmationPrompt", ""), 300),
            "reasoning": [sanitize_untrusted_text(value, 220) for value in (response_payload.get("reasoning") or [])[:6]],
            "proposedAction": response_payload.get("proposedAction"),
            "recommendations": response_payload.get("recommendations") or [],
            "conflictsDetected": response_payload.get("conflictsDetected") or [],
            "followUpSuggestions": response_payload.get("followUpSuggestions") or [],
            "proposedMemories": response_payload.get("proposedMemories") or [],
        },
        "proposedAction": response_payload.get("proposedAction"),
        "proposedMemories": response_payload.get("proposedMemories") or [],
        "followUpSuggestions": response_payload.get("followUpSuggestions") or [],
        "reasoning": (response_payload.get("reasoning") or [])[:6],
        "referencedEntity": referenced_entity or {},
        "createdAt": now,
        "expiresAt": _expires_iso(_DEFAULT_CONVERSATION_TTL_DAYS),
    }
