"""Official Google OAuth 2.0 & Gmail API v1 integration (minimum read-only scope)."""

import base64
import html
import logging
import re
import time
import urllib.parse
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from .ai_extractor import extract_from_gmail
from .inbox_pipeline import ingest_extracted_items

logger = logging.getLogger("gharwise.gmail")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"

# Targeted query to prioritise household-relevant emails and skip promotions/noise
GMAIL_HOUSEHOLD_QUERY = (
    '(school OR tuition OR swimming OR "class schedule" OR appointment OR doctor OR dentist '
    'OR flight OR train OR booking OR invoice OR bill OR "due date" OR invitation OR gathering OR party) '
    'newer_than:30d -category:promotions -category:social'
)


class GmailAuthError(Exception):
    def __init__(self, message: str, needs_attention: bool = False, status_code: int = 400):
        super().__init__(message)
        self.needs_attention = needs_attention
        self.status_code = status_code


def _decode_base64url(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8", errors="replace")


def _strip_html(raw_html: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", html.unescape(text)).strip()


def extract_email_body(payload: Dict[str, Any]) -> str:
    """Recursively extract readable text from a Gmail API message payload."""
    mime_type = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data", "")

    if mime_type == "text/plain" and body_data:
        return _decode_base64url(body_data)

    parts = payload.get("parts") or []
    plain_chunks: List[str] = []
    html_chunks: List[str] = []

    for part in parts:
        p_mime = part.get("mimeType", "")
        if p_mime.startswith("multipart/"):
            nested = extract_email_body(part)
            if nested:
                plain_chunks.append(nested)
        elif p_mime == "text/plain":
            data = part.get("body", {}).get("data", "")
            if data:
                plain_chunks.append(_decode_base64url(data))
        elif p_mime == "text/html":
            data = part.get("body", {}).get("data", "")
            if data:
                html_chunks.append(_strip_html(_decode_base64url(data)))

    if plain_chunks:
        return "\n".join(plain_chunks).strip()
    if html_chunks:
        return "\n".join(html_chunks).strip()
    if body_data:
        decoded = _decode_base64url(body_data)
        return _strip_html(decoded) if "html" in mime_type else decoded
    return ""


def get_gmail_status(
    repo: Any, token_store: Any, config: Any, household_id: str, user_id: str
) -> Dict[str, Any]:
    bundle = repo.get_household_bundle(household_id)
    integration = next(
        (
            i
            for i in bundle.get("integrations", [])
            if i.get("provider") == "Gmail" and i.get("householdId") == household_id
        ),
        None,
    )
    tokens = token_store.get_token_bundle(household_id, user_id, "gmail")

    # Never report connected unless real OAuth tokens exist
    if not tokens or not tokens.get("access_token"):
        status = (
            "needs_attention"
            if integration and integration.get("connectionState") == "needs_attention"
            else "disconnected"
        )
        return {
            "provider": "Gmail",
            "oauthConfigured": config.is_gmail_oauth_configured,
            "connectionState": status,
            "accountEmail": None,
            "scope": GMAIL_READONLY_SCOPE,
            "lastSyncedAt": integration.get("lastSyncedAt") if integration else None,
            "lastError": integration.get("lastError") if integration else None,
        }

    state = integration.get("connectionState") if integration else "connected"
    if state not in ("connected", "needs_attention"):
        state = "connected"

    return {
        "provider": "Gmail",
        "oauthConfigured": config.is_gmail_oauth_configured,
        "connectionState": state,
        "accountEmail": tokens.get("email"),
        "scope": tokens.get("scope", GMAIL_READONLY_SCOPE),
        "lastSyncedAt": integration.get("lastSyncedAt") if integration else None,
        "lastError": integration.get("lastError") if integration else None,
    }


def build_gmail_auth_url(
    token_store: Any, config: Any, household_id: str, user_id: str
) -> str:
    if not config.is_gmail_oauth_configured:
        raise GmailAuthError(
            "Google OAuth credentials (GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET) are not configured.",
            status_code=503,
        )
    state = token_store.create_signed_state(household_id, user_id)
    params = {
        "client_id": config.google_client_id,
        "redirect_uri": config.google_redirect_uri,
        "response_type": "code",
        "scope": GMAIL_READONLY_SCOPE,
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


def _upsert_gmail_integration_record(
    repo: Any,
    household_id: str,
    connection_state: str,
    account_label: str,
    last_synced_at: Optional[str] = None,
    last_error: Optional[str] = None,
) -> Dict[str, Any]:
    bundle = repo.get_household_bundle(household_id)
    existing = next(
        (
            i
            for i in bundle.get("integrations", [])
            if i.get("provider") == "Gmail" and i.get("householdId") == household_id
        ),
        None,
    )
    record = {
        "id": existing["id"] if existing else f"int-gmail-{household_id}",
        "householdId": household_id,
        "provider": "Gmail",
        "connectionState": connection_state,
        "status": (
            "Connected"
            if connection_state == "connected"
            else "Needs attention"
            if connection_state == "needs_attention"
            else "Disconnected"
        ),
        "accountLabel": account_label,
        "scope": GMAIL_READONLY_SCOPE,
        "enabled": connection_state == "connected",
        "lastSyncedAt": last_synced_at,
        "lastError": last_error,
    }
    repo.put_entity("integrations", record, "INTEGRATION")
    return record


def exchange_gmail_code(
    repo: Any,
    token_store: Any,
    config: Any,
    code: str,
    state: str,
    http_client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    parsed_state = token_store.verify_signed_state(state)
    if not parsed_state:
        raise GmailAuthError("Invalid or expired OAuth state parameter.", status_code=400)
    if not config.is_gmail_oauth_configured:
        raise GmailAuthError("Google OAuth credentials are not configured.", status_code=503)

    household_id = parsed_state["householdId"]
    user_id = parsed_state["userId"]
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)

    try:
        token_resp = client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": config.google_client_id,
                "client_secret": config.google_client_secret,
                "redirect_uri": config.google_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            logger.warning("Google OAuth token exchange failed: %s", token_resp.text)
            raise GmailAuthError(
                "Google OAuth authorization failed while exchanging code.", status_code=401
            )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise GmailAuthError("No access token returned by Google.", status_code=401)

        profile_resp = client.get(
            f"{GMAIL_API_BASE}/profile",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if profile_resp.status_code != 200:
            raise GmailAuthError("Failed to retrieve Gmail profile with granted token.", status_code=401)
        email_address = profile_resp.json().get("emailAddress", "")

        existing = token_store.get_token_bundle(household_id, user_id, "gmail") or {}
        bundle = {
            "access_token": access_token,
            "refresh_token": token_data.get("refresh_token") or existing.get("refresh_token"),
            "expires_at": int(time.time()) + int(token_data.get("expires_in", 3600)),
            "scope": token_data.get("scope", GMAIL_READONLY_SCOPE),
            "email": email_address,
        }
        token_store.save_token_bundle(household_id, user_id, "gmail", bundle)
        _upsert_gmail_integration_record(
            repo, household_id, "connected", email_address, last_error=None
        )
        return {"householdId": household_id, "userId": user_id, "email": email_address}
    finally:
        if own_client:
            client.close()


def _ensure_valid_access_token(
    repo: Any,
    token_store: Any,
    config: Any,
    household_id: str,
    user_id: str,
    client: httpx.Client,
) -> Dict[str, Any]:
    tokens = token_store.get_token_bundle(household_id, user_id, "gmail")
    if not tokens or not tokens.get("access_token"):
        raise GmailAuthError("Gmail account is not connected.", status_code=400)

    if int(tokens.get("expires_at", 0)) > int(time.time()) + 60:
        return tokens

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        _upsert_gmail_integration_record(
            repo,
            household_id,
            "needs_attention",
            tokens.get("email", "Gmail"),
            last_error="Access token expired and no refresh token is available. Please reconnect Gmail.",
        )
        raise GmailAuthError(
            "Gmail token expired and cannot be refreshed. Please reconnect Gmail.",
            needs_attention=True,
            status_code=401,
        )

    resp = client.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": config.google_client_id,
            "client_secret": config.google_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    if resp.status_code != 200:
        _upsert_gmail_integration_record(
            repo,
            household_id,
            "needs_attention",
            tokens.get("email", "Gmail"),
            last_error="Gmail permission expired or was revoked. Please reconnect.",
        )
        raise GmailAuthError(
            "Gmail permission was revoked or refresh token expired.",
            needs_attention=True,
            status_code=401,
        )

    refreshed = resp.json()
    tokens["access_token"] = refreshed["access_token"]
    tokens["expires_at"] = int(time.time()) + int(refreshed.get("expires_in", 3600))
    token_store.save_token_bundle(household_id, user_id, "gmail", tokens)
    return tokens


def disconnect_gmail(
    repo: Any,
    token_store: Any,
    household_id: str,
    user_id: str,
    http_client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    tokens = token_store.get_token_bundle(household_id, user_id, "gmail")
    if tokens and tokens.get("access_token"):
        own_client = http_client is None
        client = http_client or httpx.Client(timeout=10.0)
        try:
            client.post(GOOGLE_REVOKE_URL, params={"token": tokens["access_token"]})
        except Exception as exc:
            logger.info("Best-effort Google token revocation note: %s", exc)
        finally:
            if own_client:
                client.close()

    token_store.delete_token_bundle(household_id, user_id, "gmail")
    _upsert_gmail_integration_record(
        repo, household_id, "disconnected", "Not connected", last_error=None
    )
    return {"connectionState": "disconnected"}


def sync_gmail_messages(
    repo: Any,
    token_store: Any,
    config: Any,
    household_id: str,
    user_id: str,
    max_results: int = 12,
    http_client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)

    try:
        tokens = _ensure_valid_access_token(
            repo, token_store, config, household_id, user_id, client
        )
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        list_resp = client.get(
            f"{GMAIL_API_BASE}/messages",
            headers=headers,
            params={"q": GMAIL_HOUSEHOLD_QUERY, "maxResults": max_results},
        )
        if list_resp.status_code == 401:
            _upsert_gmail_integration_record(
                repo,
                household_id,
                "needs_attention",
                tokens.get("email", "Gmail"),
                last_error="Gmail returned 401 Unauthorized. Please reconnect.",
            )
            raise GmailAuthError("Gmail authorization expired or revoked.", needs_attention=True, status_code=401)
        if list_resp.status_code != 200:
            raise GmailAuthError(
                f"Gmail API error ({list_resp.status_code}): {list_resp.text[:200]}",
                status_code=502,
            )

        message_stubs = list_resp.json().get("messages", [])
        bundle = repo.get_household_bundle(household_id)
        members = bundle.get("members", [])
        tz = bundle.get("household", {}).get("timezone", "Asia/Kolkata")
        today_iso = datetime.now().strftime("%Y-%m-%d")

        total_created: List[Dict[str, Any]] = []
        total_duplicates = 0

        for stub in message_stubs:
            msg_id = stub["id"]
            msg_resp = client.get(
                f"{GMAIL_API_BASE}/messages/{msg_id}",
                headers=headers,
                params={"format": "full"},
            )
            if msg_resp.status_code != 200:
                continue
            msg = msg_resp.json()
            payload = msg.get("payload", {})
            hdrs = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
            subject = hdrs.get("subject", "(No Subject)")
            sender = hdrs.get("from", "Unknown Sender")
            body = extract_email_body(payload) or msg.get("snippet", "")

            extracted = extract_from_gmail(
                subject=subject,
                body=body,
                sender=sender,
                message_id=msg_id,
                members=members,
                reference_date=today_iso,
                timezone=tz,
                config=config,
            )
            created, skipped = ingest_extracted_items(
                repo=repo,
                household_id=household_id,
                extracted_items=extracted,
                external_id=f"gmail:{msg_id}",
                sender_display=sender,
                raw_preview=body,
                existing_bundle=repo.get_household_bundle(household_id),
            )
            total_created.extend(created)
            total_duplicates += skipped

        synced_at = datetime.utcnow().isoformat() + "Z"
        _upsert_gmail_integration_record(
            repo,
            household_id,
            "connected",
            tokens.get("email", "Gmail"),
            last_synced_at=synced_at,
            last_error=None,
        )
        return {
            "scannedMessages": len(message_stubs),
            "createdItems": total_created,
            "duplicatesSkipped": total_duplicates,
            "lastSyncedAt": synced_at,
        }
    finally:
        if own_client:
            client.close()


def handle_pubsub_push(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Placeholder hook for future Google Cloud Pub/Sub Gmail watch notifications.
    Decodes base64 Pub/Sub message data containing {emailAddress, historyId}.
    """
    msg = payload.get("message", {})
    data_b64 = msg.get("data", "")
    decoded = _decode_base64url(data_b64) if data_b64 else ""
    return {
        "accepted": True,
        "pubsubReady": True,
        "decodedNotification": decoded,
    }
