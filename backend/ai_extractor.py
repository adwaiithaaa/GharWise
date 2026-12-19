"""Shared AI extraction abstraction for Gmail & WhatsApp household messages."""

import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


def _parse_time_range(text: str) -> Tuple[str, str, List[str]]:
    """Extract start_time and end_time in HH:MM without inventing times when absent."""
    uncertain: List[str] = []
    # Match explicit range like "5:30 PM - 6:30 PM" or "10:00 AM to 11:30 AM"
    range_match = re.search(
        r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))\s*(?:-|–|to)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm))",
        text,
        re.IGNORECASE,
    )
    if range_match:
        s = _to_24h(range_match.group(1))
        e = _to_24h(range_match.group(2))
        return s or "", e or "", uncertain

    single = re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)|\b\d{1,2}:\d{2}\b)", text, re.IGNORECASE)
    if single:
        s = _to_24h(single.group(1))
        return s or "", "", ["end_time"] if s else ["start_time", "end_time"]

    uncertain.extend(["start_time", "end_time"])
    return "", "", uncertain


def _to_24h(token: str) -> Optional[str]:
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*$", token.lower())
    if not m:
        return None
    h = int(m.group(1))
    minute = int(m.group(2) or 0)
    mer = m.group(3)
    if mer == "pm" and h < 12:
        h += 12
    elif mer == "am" and h == 12:
        h = 0
    if 0 <= h <= 23 and 0 <= minute <= 59:
        return f"{h:02d}:{minute:02d}"
    return None


def _parse_date(text: str, reference_date: str) -> Tuple[str, bool, str]:
    """
    Parse explicit or relative dates cleanly.
    Returns (date_iso, is_ambiguous, note). Never invents an unrelated date.
    """
    base = datetime.strptime(reference_date, "%Y-%m-%d")

    # 1. YYYY-MM-DD
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    if iso:
        return iso.group(0), False, "Explicit ISO date"

    # 2. DD/MM/YYYY or DD-MM-YYYY
    dmy = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", text)
    if dmy:
        d, m, y = int(dmy.group(1)), int(dmy.group(2)), int(dmy.group(3))
        if m > 12 and d <= 12:
            d, m = m, d  # MM/DD/YYYY swap
            ambig = True
        else:
            ambig = d <= 12 and m <= 12 and d != m
        try:
            dt = datetime(y, m, d)
            return dt.strftime("%Y-%m-%d"), ambig, "Numeric date (verify day/month order)" if ambig else "Explicit date"
        except ValueError:
            pass

    # 3. "25 Dec 2026" or "25 December"
    d_mon = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(20\d{2}))?\b",
        text,
        re.IGNORECASE,
    )
    if d_mon:
        day = int(d_mon.group(1))
        mon = MONTH_MAP[d_mon.group(2).lower()]
        year = int(d_mon.group(3)) if d_mon.group(3) else base.year
        try:
            dt = datetime(year, mon, day)
            if not d_mon.group(3) and dt < base - timedelta(days=30):
                dt = datetime(year + 1, mon, day)
            return dt.strftime("%Y-%m-%d"), not bool(d_mon.group(3)), "Year inferred" if not d_mon.group(3) else "Explicit date"
        except ValueError:
            pass

    # 4. "Dec 25, 2026"
    mon_d = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?\b",
        text,
        re.IGNORECASE,
    )
    if mon_d:
        mon = MONTH_MAP[mon_d.group(1).lower()]
        day = int(mon_d.group(2))
        year = int(mon_d.group(3)) if mon_d.group(3) else base.year
        try:
            dt = datetime(year, mon, day)
            return dt.strftime("%Y-%m-%d"), not bool(mon_d.group(3)), "Year inferred" if not mon_d.group(3) else "Explicit date"
        except ValueError:
            pass

    lower = text.lower()
    if "today" in lower:
        return base.strftime("%Y-%m-%d"), False, "Today"
    if "tomorrow" in lower:
        return (base + timedelta(days=1)).strftime("%Y-%m-%d"), False, "Tomorrow"

    # 5. Relative weekday ("Thursday", "next Friday") -> ambiguous without explicit calendar date
    for day_name, wd in WEEKDAY_MAP.items():
        if re.search(rf"\b{day_name}\b", lower):
            days_ahead = (wd - base.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            dt = base + timedelta(days=days_ahead)
            return dt.strftime("%Y-%m-%d"), True, f"Relative weekday '{day_name.title()}' — confirm exact date"

    # 6. Day of month only ("on the 25th") -> ambiguous without month/year
    dom = re.search(r"\bon\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", lower)
    if dom:
        day_num = int(dom.group(1))
        try:
            dt = base.replace(day=day_num)
            if dt < base:
                month = base.month + 1
                year = base.year + (1 if month > 12 else 0)
                month = 1 if month > 12 else month
                dt = datetime(year, month, day_num)
            return dt.strftime("%Y-%m-%d"), True, f"Day-of-month only ('{dom.group(1)}') — month inferred"
        except ValueError:
            return "", True, "Ambiguous day-of-month"

    # No date found — never invent!
    return "", True, "No date found in message"


def _detect_event_type(text: str) -> str:
    low = text.lower()
    if any(w in low for w in ["bill", "invoice", "electricity", "water", "broadband", "payment", "due", "₹", "rs."]):
        return "bill_deadline"
    if any(w in low for w in ["doctor", "dentist", "clinic", "hospital", "checkup", "medical"]):
        return "doctor_appointment"
    if any(w in low for w in ["school", "parent-teacher", "ptm", "tuition", "swimming", "class", "exam"]):
        return "school_or_class"
    if any(w in low for w in ["flight", "train", "boarding", "hotel", "itinerary", "pnr"]):
        return "travel_booking"
    if any(w in low for w in ["service", "plumber", "electrician", "repair", "delivery", "maintenance"]):
        return "service_appointment"
    if any(w in low for w in ["invite", "invitation", "birthday", "diwali", "lohri", "dinner", "gathering", "party"]):
        return "family_event"
    return "reminder"


def _detect_location(text: str) -> str:
    loc = re.search(r"\b(?:at|location:|venue:)\s+([A-Z][A-Za-z0-9\s,&-]{2,40})", text)
    if loc:
        candidate = loc.group(1).strip(" .,")
        if not re.match(r"^\d{1,2}(:\d{2})?\s*(am|pm)$", candidate, re.I):
            return candidate
    return ""


def _match_member(text: str, members: List[Dict[str, Any]]) -> str:
    low = text.lower()
    for m in members:
        if m["name"].lower() in low or m.get("displayName", "").lower().split()[0] in low:
            return m["name"]
    if any(w in low for w in ["school", "swimming", "tuition", "class", "parent-teacher"]):
        child = next((m for m in members if m.get("role") == "Child"), None)
        if child:
            return child["name"]
    return ""


def _detect_recurrence(text: str) -> str:
    low = text.lower()
    if "every week" in low or "weekly" in low or re.search(r"\bevery\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", low):
        return "weekly"
    if "every month" in low or "monthly" in low:
        return "monthly"
    if "daily" in low or "every day" in low:
        return "daily"
    return "none"


def _split_multi_events(body: str) -> List[str]:
    """Split multi-event emails into individual candidate lines when clearly itemized."""
    lines = [ln.strip(" •-*\t") for ln in body.splitlines() if ln.strip()]
    eventful_lines = [
        ln for ln in lines
        if (
            re.search(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm)|today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{4}-\d{2}-\d{2})\b", ln, re.I)
            and len(ln) > 12
        )
    ]
    if len(eventful_lines) >= 2:
        return eventful_lines[:5]
    return [body]


def _extract_event_name(segment: str, subject: str, event_type: str) -> str:
    if subject and len(subject.strip()) <= 70 and "\n" not in segment:
        cleaned = re.sub(r"^(fwd:|re:)\s*", "", subject.strip(), flags=re.I)
        if len(segment) > 90:
            return cleaned
    # Clean first sentence
    first_sent = re.split(r"[.\n]", segment.strip())[0].strip()
    if len(first_sent) > 72:
        first_sent = first_sent[:69].rstrip() + "..."
    return first_sent or subject or event_type.replace("_", " ").title()


def _try_bedrock_extract(
    source: str,
    text: str,
    subject_or_id: str,
    members: List[Dict[str, Any]],
    reference_date: str,
    config: Any,
) -> Optional[List[Dict[str, Any]]]:
    if not getattr(config, "is_bedrock_configured", False):
        return None
    try:
        import boto3  # type: ignore

        client = boto3.client("bedrock-runtime", region_name=config.aws_region)
        prompt = (
            f"Extract household events/tasks/bills from this {source} message as a JSON array. "
            f"Reference date: {reference_date}. Members: {[m['name'] for m in members]}. "
            f"Never invent dates or times; leave empty string '' if uncertain. "
            f"Subject/ID: {subject_or_id}\nContent:\n{text}"
        )
        resp = client.converse(
            modelId=config.bedrock_model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"temperature": 0.1, "maxTokens": 900},
        )
        out = resp["output"]["message"]["content"][0]["text"]
        match = re.search(r"\[.*\]", out, re.DOTALL)
        if match:
            return json.loads(match.group(0))
    except Exception:
        return None
    return None


def extract_from_gmail(
    subject: str,
    body: str,
    sender: str,
    message_id: str,
    members: List[Dict[str, Any]],
    reference_date: str,
    timezone: str = "Asia/Kolkata",
    config: Any = None,
) -> List[Dict[str, Any]]:
    """Extract one or more structured Gmail review items."""
    bedrock_items = _try_bedrock_extract("gmail", body, subject, members, reference_date, config)
    if bedrock_items:
        return bedrock_items

    segments = _split_multi_events(body)
    results: List[Dict[str, Any]] = []

    for seg in segments:
        combined = f"{subject} {seg}".strip()
        date_val, date_ambig, date_note = _parse_date(combined, reference_date)
        start_t, end_t, time_uncertain = _parse_time_range(seg if len(segments) > 1 else combined)
        event_type = _detect_event_type(combined)
        location = _detect_location(combined)
        member_name = _match_member(combined, members)
        recurrence = _detect_recurrence(combined)
        event_name = _extract_event_name(seg, subject, event_type)

        uncertain_fields: List[str] = []
        if not date_val or date_ambig:
            uncertain_fields.append("date")
        uncertain_fields.extend(time_uncertain)
        if not member_name:
            uncertain_fields.append("relevant_family_member")

        confidence = 0.92
        if not date_val:
            confidence -= 0.32
        elif date_ambig:
            confidence -= 0.16
        if not start_t:
            confidence -= 0.18
        if not member_name:
            confidence -= 0.08
        confidence = round(max(0.25, min(0.98, confidence)), 2)

        tz_match = re.search(r"\b(IST|UTC|GMT|PST|EST|EDT|PDT|[+-]\d{2}:?\d{2})\b", combined)
        tz_note = tz_match.group(1) if tz_match else timezone

        results.append(
            {
                "source": "gmail",
                "email_subject": subject,
                "event_type": event_type,
                "event_name": event_name,
                "date": date_val,
                "start_time": start_t,
                "end_time": end_t,
                "location": location,
                "relevant_family_member": member_name,
                "description": seg.strip()[:300],
                "confidence": confidence,
                "uncertain_fields": sorted(set(uncertain_fields)),
                "date_note": date_note,
                "timezone": tz_note,
                "recurrence": recurrence,
                "original_reference": {
                    "message_id": message_id,
                    "sender": sender,
                    "subject": subject,
                },
            }
        )
    return results


def extract_from_whatsapp(
    message_text: str,
    message_id: str,
    sender_phone: str,
    sender_name: str,
    members: List[Dict[str, Any]],
    reference_date: str,
    timezone: str = "Asia/Kolkata",
    config: Any = None,
) -> Dict[str, Any]:
    """Extract structured household event/task/bill from an incoming WhatsApp message."""
    bedrock_items = _try_bedrock_extract(
        "whatsapp", message_text, message_id, members, reference_date, config
    )
    if bedrock_items:
        return bedrock_items[0]

    date_val, date_ambig, date_note = _parse_date(message_text, reference_date)
    start_t, end_t, time_uncertain = _parse_time_range(message_text)
    event_type = _detect_event_type(message_text)
    location = _detect_location(message_text)
    member_name = _match_member(message_text, members) or sender_name
    recurrence = _detect_recurrence(message_text)
    event_name = _extract_event_name(message_text, "", event_type)

    uncertain_fields: List[str] = []
    if not date_val or date_ambig:
        uncertain_fields.append("date")
    uncertain_fields.extend(time_uncertain)

    confidence = 0.90
    if not date_val:
        confidence -= 0.30
    elif date_ambig:
        confidence -= 0.15
    if not start_t:
        confidence -= 0.15
    confidence = round(max(0.25, min(0.98, confidence)), 2)

    return {
        "source": "whatsapp",
        "message_id": message_id,
        "event_type": event_type,
        "event_name": event_name,
        "date": date_val,
        "start_time": start_t,
        "end_time": end_t,
        "location": location,
        "relevant_family_member": member_name,
        "description": message_text.strip()[:300],
        "confidence": confidence,
        "uncertain_fields": sorted(set(uncertain_fields)),
        "date_note": date_note,
        "timezone": timezone,
        "recurrence": recurrence,
        "sender_phone": sender_phone,
    }
