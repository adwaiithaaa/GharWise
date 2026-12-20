"""Standalone, read-only Gemini intent extraction check for GharWise.

Uses synthetic household data only. It does not call the coordinator, AWS, or
DynamoDB. Configure GEMINI_API_KEY locally, then run:

    python -m pip install google-genai
    python backend/verify_gemini.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.coordinator import (  # noqa: E402
    _validate_bedrock_spec,
)
from backend.llm_providers import SYSTEM_PROMPT

MODEL_ID = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
REFERENCE_DATE = "2026-12-20"
MEMBERS = [
    {"id": "synthetic-1", "name": "Alex", "role": "Parent"},
    {"id": "synthetic-2", "name": "Sam", "role": "Parent"},
    {"id": "synthetic-3", "name": "Kid", "role": "Child"},
]
INSTRUCTION = "Please arrange grocery shopping for Friday afternoon and explain the task."
CONTEXT = {
    "referenceDate": REFERENCE_DATE,
    "members": [{"name": m["name"], "role": m["role"]} for m in MEMBERS],
    "eventsOnDate": [],
    "personalSchedulesSummary": [],
}

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING", "enum": [
            "assign_task", "reschedule_event", "create_event", "bill_lookup",
            "schedule_summary", "general_question",
        ]},
        "taskTitle": {"type": "STRING", "nullable": True},
        "memberName": {"type": "STRING", "nullable": True},
        "beneficiaryName": {"type": "STRING", "nullable": True},
        "eventTitle": {"type": "STRING", "nullable": True},
        "date": {"type": "STRING", "nullable": True},
        "startTime": {"type": "STRING", "nullable": True},
        "endTime": {"type": "STRING", "nullable": True},
        "count": {"type": "INTEGER", "nullable": True},
        "explanation": {"type": "STRING", "nullable": True},
    },
    "required": [
        "intent", "taskTitle", "memberName", "beneficiaryName", "eventTitle",
        "date", "startTime", "endTime", "count", "explanation",
    ],
}


def _sanitize_error_message(raw_message: Optional[str], api_key: str) -> str:
    """Return a bounded, secret-free error message safe for terminal output."""
    text = (raw_message or "").strip()
    if not text:
        return "<no error message provided>"
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    text = re.sub(r"AIza[0-9A-Za-z_-]{16,}", "[REDACTED_KEY]", text)
    text = re.sub(r"(?i)(x-goog-api-key|authorization)\s*[:=]\s*\S+", r"\1=[REDACTED]", text)
    text = re.sub(r"\s+", " ", text)
    return text[:400]


def _extract_error_reason(details: Any) -> str:
    """Extract safe Google ErrorInfo reason code (e.g. API_KEY_INVALID) if present."""
    if not isinstance(details, dict):
        return ""
    err = details.get("error") if isinstance(details.get("error"), dict) else details
    for entry in err.get("details") or []:
        if isinstance(entry, dict) and entry.get("reason"):
            return str(entry["reason"]).strip()
    return ""


def _classify_genai_error(
    status_code: Optional[int],
    api_status: Optional[str],
    safe_message: str,
    reason: str = "",
) -> str:
    """Classify Google GenAI API errors into clear diagnostic categories."""
    low_msg = safe_message.lower()
    upper_status = (api_status or "").upper()
    upper_reason = reason.upper()

    if (
        status_code in (401, 403)
        or upper_status in ("UNAUTHENTICATED", "PERMISSION_DENIED")
        or "API_KEY" in upper_reason
        or "api key" in low_msg
        or "api_key" in low_msg
        or "unauthenticated" in low_msg
        or "permission denied" in low_msg
    ):
        return "authentication (401/403 or invalid API key)"

    if (
        status_code == 429
        or upper_status == "RESOURCE_EXHAUSTED"
        or "quota" in low_msg
        or "rate limit" in low_msg
        or "resource exhausted" in low_msg
    ):
        return "quota (429 / resource exhausted)"

    if (
        status_code == 404
        or upper_status == "NOT_FOUND"
        or (
            "model" in low_msg
            and any(
                k in low_msg
                for k in ("not found", "not supported", "invalid model", "unknown model", "deprecated")
            )
        )
    ):
        return "invalid model"

    if status_code is not None and 500 <= status_code < 600:
        return f"server/API error ({status_code})"

    return "other API error"


def main() -> int:
    print(f"Gemini standalone verification | model={MODEL_ID}")
    print("Synthetic input only; no AWS or DynamoDB access.")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("NOT RUN: GEMINI_API_KEY is not set in this process.")
        print("Set it in your local shell/secure environment, then rerun; do not paste it into chat.")
        return 2

    try:
        from google import genai
        from google.genai import errors as genai_errors
        from google.genai import types
    except ImportError:
        print("NOT RUN: google-genai is missing. Install locally with: python -m pip install google-genai")
        return 2

    client = genai.Client()  # Reads GEMINI_API_KEY from the environment.
    prompt = (
        SYSTEM_PROMPT
        + "\nReturn all schema fields, using null where unknown.\n"
        + json.dumps({"instruction": INSTRUCTION, "householdContext": CONTEXT})
    )
    started = time.perf_counter()
    try:
        response = client.models.generate_content(
            model=MODEL_ID,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=600,
                response_mime_type="application/json",
                response_schema=RESPONSE_SCHEMA,
            ),
        )
    except genai_errors.APIError as exc:
        latency = time.perf_counter() - started
        status_code = getattr(exc, "code", None)
        api_status = getattr(exc, "status", None)
        reason = _extract_error_reason(getattr(exc, "details", None))
        safe_message = _sanitize_error_message(getattr(exc, "message", None), api_key)
        category = _classify_genai_error(status_code, api_status, safe_message, reason)
        print(f"API ERROR after {latency:.3f}s: {type(exc).__name__}")
        print(f"  Category: {category}")
        print(f"  HTTP status: {status_code if status_code is not None else 'unknown'}"
              + (f" ({api_status})" if api_status else ""))
        print(f"  Message: {safe_message}")
        return 1
    except Exception as exc:
        latency = time.perf_counter() - started
        # Non-API exceptions (e.g. network/transport) may contain request URLs; report class only.
        print(f"UNEXPECTED ERROR after {latency:.3f}s: {type(exc).__name__}")
        return 1
    latency = time.perf_counter() - started
    actual_text = getattr(response, "text", None)
    print("Actual model response:")
    print(actual_text if actual_text is not None else "<empty response>")
    usage = getattr(response, "usage_metadata", None)
    if usage:
        print("Token usage:", json.dumps({
            "prompt": getattr(usage, "prompt_token_count", None),
            "candidate": getattr(usage, "candidates_token_count", None),
            "total": getattr(usage, "total_token_count", None),
        }))
    else:
        print("Token usage: unavailable")
    print(f"Latency: {latency:.3f}s")

    try:
        raw: Any = json.loads(actual_text) if actual_text else None
    except (TypeError, json.JSONDecodeError):
        raw = None
    validated = _validate_bedrock_spec(raw, MEMBERS, [], REFERENCE_DATE)
    print("Structured output validation:", "PASS" if validated is not None else "FAIL")
    if validated is not None:
        print("Validated intent spec:")
        print(json.dumps(validated, indent=2))

    malformed = _validate_bedrock_spec({"intent": "delete_all_data"}, MEMBERS, [], REFERENCE_DATE)
    print("Malformed/unsupported output rejection:", "PASS" if malformed is None else "FAIL")
    return 0 if validated is not None and malformed is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
