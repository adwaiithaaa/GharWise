"""Unit & integration tests for GharWise Gmail OAuth 2.0, extraction, review queue & security."""

import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from backend.config import AppConfig
from backend.gmail_service import (
    GmailAuthError,
    build_gmail_auth_url,
    disconnect_gmail,
    exchange_gmail_code,
    get_gmail_status,
    sync_gmail_messages,
)
from backend.inbox_pipeline import confirm_inbox_item
from backend.repository import HouseholdRepository, build_seed_data
from backend.token_store import SecureTokenStore


def _make_config(configured: bool = True) -> AppConfig:
    return AppConfig(
        mode="demo",
        aws_region="ap-south-1",
        dynamodb_table="",
        s3_bucket="",
        bedrock_model_id="",
        cognito_user_pool_id="",
        eventbridge_bus="",
        sns_topic_arn="",
        frontend_url="http://localhost:5173",
        token_encryption_key="unit-test-encryption-secret",
        google_client_id="test-client-id.apps.googleusercontent.com" if configured else "",
        google_client_secret="test-client-secret" if configured else "",
        google_redirect_uri="http://localhost:8000/api/integrations/gmail/callback",
        gmail_pubsub_topic="",
        whatsapp_verify_token="",
        whatsapp_access_token="",
        whatsapp_phone_number_id="",
        whatsapp_app_secret="",
        whatsapp_graph_version="v21.0",
    )


def _fresh_repo(tmp_path) -> HouseholdRepository:
    repo = HouseholdRepository(_make_config())
    repo._local_path = str(tmp_path / "store.json")
    repo._data = build_seed_data()
    return repo


def _b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("utf-8").rstrip("=")


def test_gmail_disconnected_by_default_and_requires_env_credentials(tmp_path):
    repo = _fresh_repo(tmp_path)
    store = SecureTokenStore("secret", str(tmp_path / "tokens.json"))
    unconfigured = _make_config(configured=False)

    status = get_gmail_status(repo, store, unconfigured, "hh-sharma", "mem-adwaitha")
    assert status["connectionState"] == "disconnected"
    assert status["oauthConfigured"] is False
    assert status["accountEmail"] is None

    try:
        build_gmail_auth_url(store, unconfigured, "hh-sharma", "mem-adwaitha")
        assert False, "Expected GmailAuthError when credentials missing"
    except GmailAuthError as err:
        assert err.status_code == 503


def test_gmail_oauth_sync_confirm_and_duplicate_prevention(tmp_path):
    repo = _fresh_repo(tmp_path)
    store = SecureTokenStore("secret", str(tmp_path / "tokens.json"))
    cfg = _make_config(configured=True)

    auth_url = build_gmail_auth_url(store, cfg, "hh-sharma", "mem-adwaitha")
    qs = parse_qs(urlparse(auth_url).query)
    assert qs["scope"][0] == "https://www.googleapis.com/auth/gmail.readonly"
    state = qs["state"][0]

    email_body = (
        "Dear Parents,\n"
        "• Aarav Dental Checkup on 2026-12-22 from 10:30 AM to 11:30 AM at SmileCare Clinic\n"
        "• Anya Annual Art Showcase on Thursday at 4:00 PM at Kala Studio\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.mock-access",
                    "refresh_token": "1//mock-refresh",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/gmail.readonly",
                },
            )
        if url.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "adwaitha.home@gmail.com"})
        if "/messages?" in url:
            return httpx.Response(200, json={"messages": [{"id": "msg-101", "threadId": "thr-1"}]})
        if "/messages/msg-101" in url:
            return httpx.Response(
                200,
                json={
                    "id": "msg-101",
                    "payload": {
                        "mimeType": "text/plain",
                        "headers": [
                            {"name": "Subject", "value": "Upcoming Family Schedule Updates"},
                            {"name": "From", "value": "School Office <office@school.edu>"},
                        ],
                        "body": {"data": _b64url(email_body)},
                    },
                },
            )
        if url.startswith("https://oauth2.googleapis.com/revoke"):
            return httpx.Response(200, json={})
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))

    # 1. Connect Gmail via OAuth callback
    res = exchange_gmail_code(repo, store, cfg, "auth-code-123", state, http_client=mock_client)
    assert res["email"] == "adwaitha.home@gmail.com"
    status = get_gmail_status(repo, store, cfg, "hh-sharma", "mem-adwaitha")
    assert status["connectionState"] == "connected"
    assert status["accountEmail"] == "adwaitha.home@gmail.com"

    # 2. Sync emails -> multi-event extraction into review queue
    sync_res = sync_gmail_messages(repo, store, cfg, "hh-sharma", "mem-adwaitha", http_client=mock_client)
    assert sync_res["scannedMessages"] == 1
    assert len(sync_res["createdItems"]) == 2
    assert sync_res["duplicatesSkipped"] == 0

    first_item = sync_res["createdItems"][0]
    second_item = sync_res["createdItems"][1]
    assert first_item["extractedDate"] == "2026-12-22"
    assert first_item["extractedTime"] == "10:30"
    assert "date" in second_item["uncertainFields"]  # Thursday is marked uncertain!

    # 3. Re-syncing the same email skips duplicates
    resync = sync_gmail_messages(repo, store, cfg, "hh-sharma", "mem-adwaitha", http_client=mock_client)
    assert len(resync["createdItems"]) == 0
    assert resync["duplicatesSkipped"] == 2

    # 4. Confirm first item -> adds to household calendar & notifies
    bundle = repo.get_household_bundle("hh-sharma")
    viewer = next(m for m in bundle["members"] if m["id"] == "mem-adwaitha")
    events_before = len(bundle["events"])
    confirmed = confirm_inbox_item(repo, bundle, viewer, first_item["id"], "add_to_calendar")
    assert confirmed["createdEvent"] is not None
    assert len(repo.get_household_bundle("hh-sharma")["events"]) == events_before + 1

    # 5. Confirming same item again does not duplicate calendar event
    bundle_after = repo.get_household_bundle("hh-sharma")
    confirmed_again = confirm_inbox_item(repo, bundle_after, viewer, first_item["id"], "add_to_calendar")
    assert confirmed_again.get("duplicatePrevented") is True
    assert len(repo.get_household_bundle("hh-sharma")["events"]) == events_before + 1

    # 6. Disconnect removes tokens & updates status
    disconnect_gmail(repo, store, "hh-sharma", "mem-adwaitha", http_client=mock_client)
    assert get_gmail_status(repo, store, cfg, "hh-sharma", "mem-adwaitha")["connectionState"] == "disconnected"


def test_gmail_expired_revoked_token_marks_needs_attention(tmp_path):
    repo = _fresh_repo(tmp_path)
    store = SecureTokenStore("secret", str(tmp_path / "tokens.json"))
    cfg = _make_config(configured=True)

    store.save_token_bundle(
        "hh-sharma",
        "mem-adwaitha",
        "gmail",
        {
            "access_token": "expired-token",
            "refresh_token": "revoked-refresh",
            "expires_at": int(time.time()) - 300,
            "email": "adwaitha@gmail.com",
        },
    )

    def revoked_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    client = httpx.Client(transport=httpx.MockTransport(revoked_handler))
    try:
        sync_gmail_messages(repo, store, cfg, "hh-sharma", "mem-adwaitha", http_client=client)
        assert False, "Expected GmailAuthError"
    except GmailAuthError as err:
        assert err.needs_attention is True
        assert err.status_code == 401

    status = get_gmail_status(repo, store, cfg, "hh-sharma", "mem-adwaitha")
    assert status["connectionState"] == "needs_attention"


def test_cross_household_isolation_on_fastapi_inbox():
    from backend import fastapi_app

    client = TestClient(fastapi_app.app)
    resp = client.get(
        "/api/inbox",
        headers={"X-Household-Id": "hh-sharma", "X-Demo-User-Id": "mem-patel-meera"},
    )
    assert resp.status_code == 403
