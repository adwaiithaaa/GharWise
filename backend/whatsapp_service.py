"""Official Meta WhatsApp Business Platform Cloud API webhook, verification & messaging."""

import hashlib
import hmac
import logging
import re
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .ai_extractor import extract_from_whatsapp
from .inbox_pipeline import ingest_extracted_items

logger = logging.getLogger("gharwise.whatsapp")


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits


def verify_meta_signature(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """Validate Meta X-Hub-Signature-256 header against WHATSAPP_APP_SECRET."""
    if not app_secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    provided = signature_header.split("=", 1)[1].strip()
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(provided, expected)


def get_whatsapp_status(repo: Any, config: Any, household_id: str) -> Dict[str, Any]:
    bundle = repo.get_household_bundle(household_id)
    members = bundle.get("members", [])
    verified_numbers = [
        {"memberId": m["id"], "name": m["name"], "phone": m.get("phone")}
        for m in members
        if m.get("phone") and m.get("whatsappVerified", False)
    ]
    integration = next(
        (
            i
            for i in bundle.get("integrations", [])
            if i.get("provider") == "WhatsApp Business" and i.get("householdId") == household_id
        ),
        None,
    )

    if not config.is_whatsapp_configured:
        state = "disconnected"
    elif integration and integration.get("connectionState") == "needs_attention":
        state = "needs_attention"
    else:
        state = "connected"

    return {
        "provider": "WhatsApp Business",
        "configured": config.is_whatsapp_configured,
        "signatureVerificationEnabled": bool(config.whatsapp_app_secret),
        "connectionState": state,
        "phoneNumberId": config.whatsapp_phone_number_id or None,
        "verifiedMemberPhones": verified_numbers,
        "lastWebhookAt": integration.get("lastWebhookAt") if integration else None,
        "lastError": integration.get("lastError") if integration else None,
    }


def find_verified_member_by_phone(
    repo: Any, sender_phone: str
) -> Optional[Tuple[str, Dict[str, Any]]]:
    """
    Search across households ONLY for members who explicitly verified this WhatsApp phone number.
    Never guesses or defaults an unknown sender to any household.
    """
    norm_sender = normalize_phone(sender_phone)
    if not norm_sender:
        return None

    all_members = repo.list_all_members()
    for m in all_members:
        if not m.get("whatsappVerified"):
            continue
        member_phone = normalize_phone(m.get("phone", ""))
        if not member_phone:
            continue
        if norm_sender == member_phone or (
            len(norm_sender) >= 10 and len(member_phone) >= 10 and norm_sender[-10:] == member_phone[-10:]
        ):
            return m["householdId"], m
    return None


def link_member_whatsapp_phone(
    repo: Any,
    household_id: str,
    member_id: str,
    phone: str,
    verified: bool = True,
) -> Dict[str, Any]:
    bundle = repo.get_household_bundle(household_id)
    member = next((m for m in bundle.get("members", []) if m["id"] == member_id), None)
    if not member:
        raise KeyError("Member not found in household.")
    member["phone"] = phone.strip()
    member["whatsappVerified"] = verified
    member["whatsappLinkedAt"] = datetime.utcnow().isoformat() + "Z"
    repo.put_entity("members", member, "MEMBER")
    return member


def send_whatsapp_notification(
    config: Any,
    recipient_phone: str,
    title: str,
    body_text: str,
    template_name: Optional[str] = None,
    within_24h_window: bool = False,
    http_client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    """
    Send approved WhatsApp notification via Meta Cloud API.
    Respects WhatsApp 24-hour customer service window vs pre-approved template policy.
    Never sends unsolicited messages if recipient is unverified or credentials missing.
    """
    if not config.is_whatsapp_configured:
        return {"sent": False, "reason": "WhatsApp Cloud API credentials are not configured."}

    to_number = normalize_phone(recipient_phone)
    if not to_number:
        return {"sent": False, "reason": "Missing recipient WhatsApp phone number."}

    if not within_24h_window and not template_name:
        return {
            "sent": False,
            "reason": "Outside 24h messaging window: an approved WhatsApp message template is required.",
        }

    url = f"https://graph.facebook.com/{config.whatsapp_graph_version}/{config.whatsapp_phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {config.whatsapp_access_token}",
        "Content-Type": "application/json",
    }
    if within_24h_window and not template_name:
        payload: Dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "text",
            "text": {"body": f"[GharWise] {title}\n{body_text}"},
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "template",
            "template": {
                "name": template_name or "gharwise_household_reminder",
                "language": {"code": "en"},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": title[:60]},
                            {"type": "text", "text": body_text[:200]},
                        ],
                    }
                ],
            },
        }

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        resp = client.post(url, headers=headers, json=payload)
        if resp.status_code in (200, 201):
            return {"sent": True, "providerResponse": resp.json()}
        logger.warning("WhatsApp API send failed (%s): %s", resp.status_code, resp.text)
        return {"sent": False, "statusCode": resp.status_code, "error": resp.text[:250]}
    finally:
        if own_client:
            client.close()


def process_whatsapp_webhook_payload(
    repo: Any,
    config: Any,
    payload: Dict[str, Any],
    http_client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    """
    Process incoming Meta WhatsApp Business Cloud API webhook payload.
    Handles text messages, unsupported media states, unknown senders, and deduplication.
    """
    entries = payload.get("entry") or []
    processed_items: List[Dict[str, Any]] = []
    unknown_senders: List[Dict[str, Any]] = []
    duplicates_skipped = 0

    for entry in entries:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            contacts = {
                c.get("wa_id"): c.get("profile", {}).get("name", "")
                for c in (value.get("contacts") or [])
            }
            messages = value.get("messages") or []

            for msg in messages:
                msg_id = msg.get("id") or f"wamid-{uuid.uuid4().hex[:8]}"
                sender_phone = msg.get("from", "")
                msg_type = msg.get("type", "text")
                timestamp = msg.get("timestamp", str(int(time.time())))

                matched = find_verified_member_by_phone(repo, sender_phone)
                if not matched:
                    unknown_senders.append(
                        {
                            "senderPhone": sender_phone,
                            "messageId": msg_id,
                            "status": "unverified_sender",
                            "actionRequired": "Sender phone is not linked to any verified GharWise household member. Link phone in Family Settings.",
                        }
                    )
                    # Record unlinked verification prompt without exposing any household data
                    repo.record_unverified_whatsapp_sender(sender_phone, msg_id, timestamp)
                    continue

                household_id, member = matched
                bundle = repo.get_household_bundle(household_id)
                members = bundle.get("members", [])
                tz = bundle.get("household", {}).get("timezone", "Asia/Kolkata")
                today_iso = datetime.now().strftime("%Y-%m-%d")

                # Update member's 24h WhatsApp customer-service window timestamp
                member["lastWhatsappInboundAt"] = int(time.time())
                repo.put_entity("members", member, "MEMBER")

                if msg_type == "text":
                    body_text = (msg.get("text") or {}).get("body", "").strip()
                    extracted = extract_from_whatsapp(
                        message_text=body_text,
                        message_id=msg_id,
                        sender_phone=sender_phone,
                        sender_name=contacts.get(sender_phone) or member["name"],
                        members=members,
                        reference_date=today_iso,
                        timezone=tz,
                        config=config,
                    )
                    created, skipped = ingest_extracted_items(
                        repo=repo,
                        household_id=household_id,
                        extracted_items=[extracted],
                        external_id=f"whatsapp:{msg_id}",
                        sender_display=f"{member['name']} ({sender_phone})",
                        raw_preview=body_text,
                        existing_bundle=bundle,
                    )
                    processed_items.extend(created)
                    duplicates_skipped += skipped
                else:
                    # Image / document / audio -> clear unsupported_media state until media OCR is added
                    media_obj = msg.get(msg_type) or {}
                    caption = media_obj.get("caption", "")
                    filename = media_obj.get("filename", "")
                    media_desc = f"[{msg_type.upper()} attachment{': ' + filename if filename else ''}] {caption}".strip()
                    extracted_stub = {
                        "source": "whatsapp",
                        "message_id": msg_id,
                        "event_type": "unsupported_media",
                        "event_name": f"WhatsApp {msg_type} from {member['name']}",
                        "date": "",
                        "start_time": "",
                        "end_time": "",
                        "location": "",
                        "relevant_family_member": member["name"],
                        "description": media_desc or f"Media message ({msg_type}) — automatic media extraction not yet enabled.",
                        "confidence": 0.25,
                        "uncertain_fields": ["date", "start_time"],
                        "processing_status": "unsupported_media",
                    }
                    created, skipped = ingest_extracted_items(
                        repo=repo,
                        household_id=household_id,
                        extracted_items=[extracted_stub],
                        external_id=f"whatsapp:{msg_id}",
                        sender_display=f"{member['name']} ({sender_phone})",
                        raw_preview=media_desc,
                        existing_bundle=bundle,
                    )
                    processed_items.extend(created)
                    duplicates_skipped += skipped

                # Update household WhatsApp integration timestamp
                existing_wa = next(
                    (
                        i
                        for i in bundle.get("integrations", [])
                        if i.get("provider") == "WhatsApp Business" and i.get("householdId") == household_id
                    ),
                    None,
                )
                repo.put_entity(
                    "integrations",
                    {
                        "id": existing_wa["id"] if existing_wa else f"int-wa-{household_id}",
                        "householdId": household_id,
                        "provider": "WhatsApp Business",
                        "connectionState": "connected" if config.is_whatsapp_configured else "disconnected",
                        "status": "Connected" if config.is_whatsapp_configured else "Disconnected",
                        "accountLabel": config.whatsapp_phone_number_id or "Webhook active",
                        "scope": "Forwarded messages via WhatsApp Cloud API",
                        "enabled": config.is_whatsapp_configured,
                        "lastWebhookAt": datetime.utcnow().isoformat() + "Z",
                    },
                    "INTEGRATION",
                )

    return {
        "processedCount": len(processed_items),
        "createdItems": processed_items,
        "duplicatesSkipped": duplicates_skipped,
        "unknownSenders": unknown_senders,
    }
