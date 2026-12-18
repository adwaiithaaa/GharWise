"""Unit & integration tests for GharWise WhatsApp Cloud API webhook, linking, extraction & security."""

import hashlib
import hmac
import json

import httpx
from fastapi.testclient import TestClient

from backend import fastapi_app
from backend.config import AppConfig
from backend.inbox_pipeline import confirm_inbox_item
from backend.repository import HouseholdRepository, build_seed_data
from backend.whatsapp_service import (
    link_member_whatsapp_phone,
    process_whatsapp_webhook_payload,
    send_whatsapp_notification,
    verify_meta_signature,
)


def _wa_config(configured: bool = True) -> AppConfig:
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
        token_encryption_key="test-secret",
        google_client_id="",
        google_client_secret="",
        google_redirect_uri="",
        gmail_pubsub_topic="",
        whatsapp_verify_token="test-verify-token" if configured else "",
        whatsapp_access_token="EAA-test-wa-token" if configured else "",
        whatsapp_phone_number_id="123456789012345" if configured else "",
        whatsapp_app_secret="meta-app-secret-xyz" if configured else "",
        whatsapp_graph_version="v21.0",
    )


def _fresh_repo(tmp_path) -> HouseholdRepository:
    repo = HouseholdRepository(_wa_config())
    repo._local_path = str(tmp_path / "wa_store.json")
    repo._data = build_seed_data()
    return repo


def _meta_payload(msg_id: str, from_phone: str, body: str, msg_type: str = "text") -> dict:
    msg_obj = {"from": from_phone, "id": msg_id, "timestamp": "1734440000", "type": msg_type}
    if msg_type == "text":
        msg_obj["text"] = {"body": body}
    else:
        msg_obj[msg_type] = {"id": "media-1", "mime_type": "image/jpeg", "caption": body}

    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "contacts": [{"wa_id": from_phone, "profile": {"name": "Rohan"}}],
                            "messages": [msg_obj],
                        },
                    }
                ],
            }
        ],
    }


def test_whatsapp_webhook_verification_and_signature(tmp_path):
    old_cfg = fastapi_app._CONFIG
    old_repo = fastapi_app._REPO
    try:
        cfg = _wa_config(configured=True)
        fastapi_app._CONFIG = cfg
        fastapi_app._REPO = _fresh_repo(tmp_path)
        client = TestClient(fastapi_app.app)

        # Valid verification challenge
        ok = client.get(
            "/api/integrations/whatsapp/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "test-verify-token",
                "hub.challenge": "99887766",
            },
        )
        assert ok.status_code == 200
        assert ok.text == "99887766"

        # Invalid verify token rejected
        bad = client.get(
            "/api/integrations/whatsapp/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong-token",
                "hub.challenge": "99887766",
            },
        )
        assert bad.status_code == 403

        # Invalid signature rejected on POST
        raw = json.dumps(_meta_payload("wamid-sig-1", "919820011002", "Swimming at 6 PM")).encode()
        bad_sig = client.post(
            "/api/integrations/whatsapp/webhook",
            content=raw,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=deadbeef"},
        )
        assert bad_sig.status_code == 401

        # Valid HMAC signature accepted
        sig = "sha256=" + hmac.new(b"meta-app-secret-xyz", raw, hashlib.sha256).hexdigest()
        assert verify_meta_signature(raw, sig, "meta-app-secret-xyz") is True
    finally:
        fastapi_app._CONFIG = old_cfg
        fastapi_app._REPO = old_repo


def test_whatsapp_verified_sender_extraction_confirm_and_duplicates(tmp_path):
    repo = _fresh_repo(tmp_path)
    cfg = _wa_config(configured=True)

    # Link Dad's WhatsApp number inside Sharma household
    link_member_whatsapp_phone(repo, "hh-sharma", "mem-rohan", "+91-98200-11002", verified=True)

    # 1. Unknown sender must NEVER be assigned to any household
    unknown = process_whatsapp_webhook_payload(
        repo, cfg, _meta_payload("wamid-unk-1", "919999999999", "Pick up Aarav at 6 PM")
    )
    assert unknown["processedCount"] == 0
    assert len(unknown["unknownSenders"]) == 1
    assert unknown["unknownSenders"][0]["status"] == "unverified_sender"

    # 2. Verified sender forwards message with relative date -> extracted & flagged uncertain
    res = process_whatsapp_webhook_payload(
        repo,
        cfg,
        _meta_payload(
            "wamid-101",
            "919820011002",
            "Swimming class has been moved to Thursday at 6 PM.",
        ),
    )
    assert res["processedCount"] == 1
    item = res["createdItems"][0]
    assert item["source"] == "WhatsApp"
    assert item["extractedTime"] == "18:00"
    assert "date" in item["uncertainFields"]

    # 3. Duplicate webhook delivery is skipped
    dup = process_whatsapp_webhook_payload(
        repo,
        cfg,
        _meta_payload(
            "wamid-101",
            "919820011002",
            "Swimming class has been moved to Thursday at 6 PM.",
        ),
    )
    assert dup["processedCount"] == 0
    assert dup["duplicatesSkipped"] == 1

    # 4. Confirm item -> adds to household calendar
    bundle = repo.get_household_bundle("hh-sharma")
    viewer = next(m for m in bundle["members"] if m["id"] == "mem-rohan")
    before = len(bundle["events"])
    confirmed = confirm_inbox_item(repo, bundle, viewer, item["id"], "add_to_calendar")
    assert confirmed["createdEvent"] is not None
    assert len(repo.get_household_bundle("hh-sharma")["events"]) == before + 1

    # 5. Image attachment -> marked unsupported_media cleanly
    media_res = process_whatsapp_webhook_payload(
        repo,
        cfg,
        _meta_payload("wamid-img-1", "919820011002", "School circular photo", msg_type="image"),
    )
    assert media_res["processedCount"] == 1
    assert media_res["createdItems"][0]["processingStatus"] == "unsupported_media"


def test_whatsapp_outbound_notification_respects_policy_and_window():
    cfg = _wa_config(configured=True)

    # Outside 24h window without approved template -> blocked by policy
    blocked = send_whatsapp_notification(
        cfg, "919820011002", "Reminder", "Swimming at 6 PM", within_24h_window=False
    )
    assert blocked["sent"] is False
    assert "template" in blocked["reason"].lower()

    # Approved template succeeds when Graph API returns 200
    def graph_ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"messages": [{"id": "wamid.out.1"}]})

    sent = send_whatsapp_notification(
        cfg,
        "919820011002",
        "Reminder",
        "Swimming at 6 PM",
        template_name="gharwise_household_reminder",
        within_24h_window=False,
        http_client=httpx.Client(transport=httpx.MockTransport(graph_ok)),
    )
    assert sent["sent"] is True
