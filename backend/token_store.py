"""Encrypted OAuth token storage & HMAC-signed CSRF state management."""

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken


def _derive_fernet_key(secret_material: str) -> bytes:
    digest = hashlib.sha256(secret_material.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class SecureTokenStore:
    """Stores encrypted OAuth credentials server-side; never exposes tokens to the frontend."""

    def __init__(self, encryption_secret: str = "", storage_path: Optional[str] = None):
        material = (
            encryption_secret
            or os.getenv("GHARWISE_TOKEN_ENCRYPTION_KEY")
            or "gharwise-local-dev-ephemeral-secret-change-in-prod"
        )
        self._secret_bytes = material.encode("utf-8")
        self._fernet = Fernet(_derive_fernet_key(material))
        self._path = storage_path or os.path.join(os.path.dirname(__file__), ".oauth_tokens.json")
        self._records: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        if os.path.exists(self._path):
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _save(self) -> None:
        try:
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(self._records, f, indent=2)
        except Exception:
            pass

    @staticmethod
    def _key(household_id: str, user_id: str, provider: str) -> str:
        return f"{household_id}::{user_id}::{provider}"

    def save_token_bundle(
        self, household_id: str, user_id: str, provider: str, payload: Dict[str, Any]
    ) -> None:
        raw = json.dumps(payload).encode("utf-8")
        encrypted = self._fernet.encrypt(raw).decode("utf-8")
        self._records[self._key(household_id, user_id, provider)] = {
            "ciphertext": encrypted,
            "updatedAt": int(time.time()),
        }
        self._save()

    def get_token_bundle(
        self, household_id: str, user_id: str, provider: str
    ) -> Optional[Dict[str, Any]]:
        entry = self._records.get(self._key(household_id, user_id, provider))
        if not entry:
            return None
        try:
            decrypted = self._fernet.decrypt(entry["ciphertext"].encode("utf-8"))
            return json.loads(decrypted.decode("utf-8"))
        except (InvalidToken, Exception):
            return None

    def delete_token_bundle(self, household_id: str, user_id: str, provider: str) -> bool:
        key = self._key(household_id, user_id, provider)
        if key in self._records:
            del self._records[key]
            self._save()
            return True
        return False

    def create_signed_state(self, household_id: str, user_id: str, ttl_seconds: int = 600) -> str:
        payload = {
            "householdId": household_id,
            "userId": user_id,
            "exp": int(time.time()) + ttl_seconds,
        }
        encoded = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
        sig = hmac.new(self._secret_bytes, encoded.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{encoded}.{sig}"

    def verify_signed_state(self, state: str) -> Optional[Dict[str, Any]]:
        try:
            encoded, sig = state.split(".", 1)
            expected = hmac.new(
                self._secret_bytes, encoded.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return None
            payload = json.loads(base64.urlsafe_b64decode(encoded.encode("utf-8")).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                return None
            return payload
        except Exception:
            return None
