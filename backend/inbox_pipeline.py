"""Shared 10-step Gmail & WhatsApp ingestion, deduplication, and confirmation pipeline."""

import hashlib
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .coordinator import detect_conflicts
from .integrations import dispatch_notification


def _dedupe_fingerprint(source: str, external_id: str, event_name: str, date_str: str, start_time: str) -> str:
    raw = f"{source.lower()}::{external_id}::{event_name.strip().lower()}::{date_str}::{start_time}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def ingest_extracted_items(
    repo: Any,
    household_id: str,
    extracted_items: List[Dict[str, Any]],
    external_id: str,
    sender_display: str,
    raw_preview: str,
    existing_bundle: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Shared pipeline steps 3-7:
    - Match member IDs
    - Validate dates & flag ambiguous fields
    - Detect duplicates against reviewQueue AND existing calendar/tasks
    - Persist pending reviewQueue items (never auto-creating calendar events)
    Returns (created_items, skipped_duplicates_count).
    """
    members = existing_bundle.get("members", [])
    existing_review = existing_bundle.get("reviewQueue", [])
    existing_events = existing_bundle.get("events", [])
    existing_fingerprints = {r.get("dedupeKey") for r in existing_review if r.get("dedupeKey")}

    created: List[Dict[str, Any]] = []
    skipped = 0

    for item in extracted_items:
        event_name = item.get("event_name") or item.get("email_subject") or "Household Item"
        date_val = item.get("date", "")
        start_time = item.get("start_time", "")
        source = item.get("source", "gmail")

        fp = _dedupe_fingerprint(source, external_id, event_name, date_val, start_time)
        if fp in existing_fingerprints:
            skipped += 1
            continue

        # Also check if an identical calendar event already exists for that date/title/start_time
        calendar_dup = any(
            e.get("date") == date_val
            and e.get("startTime") == start_time
            and e.get("title", "").lower() == event_name.lower()
            for e in existing_events
        )
        if calendar_dup:
            skipped += 1
            continue

        member_name = (item.get("relevant_family_member") or "").lower()
        matched_member = next(
            (m for m in members if m["name"].lower() == member_name or member_name in m.get("displayName", "").lower()),
            None,
        )

        event_type = item.get("event_type", "reminder")
        extracted_type = "Bill" if event_type == "bill_deadline" else "Event"

        review_item = {
            "id": f"rev-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "source": "Gmail" if source == "gmail" else "WhatsApp",
            "sourceKey": source,
            "externalMessageId": external_id,
            "dedupeKey": fp,
            "sender": sender_display,
            "subject": item.get("email_subject") or raw_preview[:140],
            "rawMessage": raw_preview[:500],
            "extractedType": extracted_type,
            "eventType": event_type,
            "extractedTitle": event_name,
            "extractedDate": date_val,
            "extractedTime": start_time,
            "endTime": item.get("end_time", ""),
            "location": item.get("location", ""),
            "suggestedMemberId": matched_member["id"] if matched_member else "",
            "suggestedMemberName": matched_member["name"] if matched_member else item.get("relevant_family_member", ""),
            "description": item.get("description", ""),
            "confidence": float(item.get("confidence", 0.5)),
            "uncertainFields": item.get("uncertain_fields", []),
            "dateNote": item.get("date_note", ""),
            "timezone": item.get("timezone", "Asia/Kolkata"),
            "recurrence": item.get("recurrence", "none"),
            "processingStatus": item.get("processing_status", "ready"),
            "originalReference": item.get("original_reference", {"message_id": external_id}),
            "extractedPayload": item,
            "status": "pending",
            "createdAt": datetime.utcnow().isoformat() + "Z",
        }

        repo.put_entity("reviewQueue", review_item, "REVIEW")
        existing_fingerprints.add(fp)
        created.append(review_item)

    return created, skipped


def confirm_inbox_item(
    repo: Any,
    bundle: Dict[str, Any],
    viewer: Dict[str, Any],
    item_id: str,
    action: str,
    overrides: Optional[Dict[str, Any]] = None,
    config: Any = None,
) -> Dict[str, Any]:
    """
    Shared pipeline steps 8-10:
    Confirm user decision (add_to_calendar | create_task | edit | reject | mark_reviewed).
    Prevents duplicate calendar events if the same item or equivalent event already exists.
    """
    overrides = overrides or {}
    household_id = viewer["householdId"]
    review_items = bundle.get("reviewQueue", [])
    item = next((r for r in review_items if r["id"] == item_id), None)
    if not item:
        raise KeyError("Inbox item not found in household.")

    # Apply edits if provided
    if overrides:
        for k_src, k_dst in [
            ("title", "extractedTitle"),
            ("date", "extractedDate"),
            ("startTime", "extractedTime"),
            ("endTime", "endTime"),
            ("location", "location"),
            ("memberId", "suggestedMemberId"),
            ("description", "description"),
        ]:
            if k_src in overrides and overrides[k_src] is not None:
                item[k_dst] = overrides[k_src]

    if action == "edit":
        repo.put_entity("reviewQueue", item, "REVIEW")
        return {"reviewItem": item, "createdEvent": None, "createdTask": None}

    if action == "reject":
        item["status"] = "rejected"
        repo.put_entity("reviewQueue", item, "REVIEW")
        return {"reviewItem": item, "createdEvent": None, "createdTask": None}

    if action == "mark_reviewed":
        item["status"] = "reviewed"
        repo.put_entity("reviewQueue", item, "REVIEW")
        return {"reviewItem": item, "createdEvent": None, "createdTask": None}

    created_event = None
    created_task = None

    if action == "add_to_calendar":
        event_date = item.get("extractedDate") or datetime.now().strftime("%Y-%m-%d")
        start_t = item.get("extractedTime") or "09:00"
        end_t = item.get("endTime")
        if not end_t:
            h, m = map(int, start_t.split(":"))
            end_mins = min(23 * 60 + 59, h * 60 + m + 60)
            end_t = f"{end_mins // 60:02d}:{end_mins % 60:02d}"

        member_id = item.get("suggestedMemberId") or viewer["id"]
        title = item.get("extractedTitle") or "Household Event"

        # Duplicate event prevention on calendar
        existing_dup = next(
            (
                e
                for e in bundle.get("events", [])
                if (e.get("sourceInboxItemId") == item["id"])
                or (
                    e.get("date") == event_date
                    and e.get("startTime") == start_t
                    and e.get("title", "").lower() == title.lower()
                )
            ),
            None,
        )
        if existing_dup:
            item["status"] = "approved"
            repo.put_entity("reviewQueue", item, "REVIEW")
            return {
                "reviewItem": item,
                "createdEvent": existing_dup,
                "duplicatePrevented": True,
            }

        conflicts = detect_conflicts(
            bundle.get("events", []), member_id, event_date, start_t, end_t
        )
        created_event = {
            "id": f"evt-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": title,
            "memberId": member_id,
            "assignedToId": member_id,
            "date": event_date,
            "startTime": start_t,
            "endTime": end_t,
            "category": "Class" if "class" in title.lower() or "swim" in title.lower() else "Appointment" if "doctor" in title.lower() or "meeting" in title.lower() else "Family",
            "location": item.get("location", ""),
            "recurrence": item.get("recurrence", "none"),
            "reminderMinutes": 30,
            "visibility": "full",
            "status": "Confirmed",
            "sourceInboxItemId": item["id"],
            "source": item.get("source"),
        }
        repo.put_entity("events", created_event, "EVENT")
        item["status"] = "approved"
        repo.put_entity("reviewQueue", item, "REVIEW")

        notif = {
            "id": f"not-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": f"{item.get('source', 'Inbox')} Event Confirmed",
            "message": f"Added '{title}' on {event_date} at {start_t} to the shared calendar.",
            "type": "event",
            "read": False,
            "channel": "In-App",
            "createdAt": "Just now",
        }
        repo.put_entity("notifications", notif, "NOTIFICATION")
        if config:
            dispatch_notification(household_id, notif["title"], notif["message"], "In-App", config)

        return {
            "reviewItem": item,
            "createdEvent": created_event,
            "conflicts": conflicts,
        }

    if action == "create_task":
        due_date = item.get("extractedDate") or datetime.now().strftime("%Y-%m-%d")
        assignee_id = item.get("suggestedMemberId") or viewer["id"]
        title = item.get("extractedTitle") or "Household Task"
        created_task = {
            "id": f"tsk-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": title,
            "assignedToId": assignee_id,
            "createdById": viewer["id"],
            "dueDate": due_date,
            "priority": "High" if item.get("extractedType") == "Bill" else "Medium",
            "category": "Bills" if item.get("extractedType") == "Bill" else "Inbox",
            "status": "Pending",
            "accepted": assignee_id == viewer["id"],
            "sourceInboxItemId": item["id"],
        }
        repo.put_entity("tasks", created_task, "TASK")
        item["status"] = "approved"
        repo.put_entity("reviewQueue", item, "REVIEW")

        notif = {
            "id": f"not-{uuid.uuid4().hex[:8]}",
            "householdId": household_id,
            "title": f"{item.get('source', 'Inbox')} Task Created",
            "message": f"Created task '{title}' due {due_date}.",
            "type": "task",
            "read": False,
            "channel": "In-App",
            "createdAt": "Just now",
        }
        repo.put_entity("notifications", notif, "NOTIFICATION")
        return {"reviewItem": item, "createdTask": created_task}

    raise ValueError(f"Unsupported inbox confirmation action: {action}")
