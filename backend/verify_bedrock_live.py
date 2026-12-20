"""
Live Amazon Bedrock verification for GharWise — READ-ONLY.

- Uses the real configured BEDROCK_MODEL_ID / AWS_REGION.
- Sends synthetic household data only (no real family information).
- Performs NO DynamoDB writes, NO suggestion/event/task creation,
  NO household actions.
- Prints validation results; never prints credentials or tokens.

Run:
    python backend/verify_bedrock_live.py

Requires AWS credentials in the environment (AWS_ACCESS_KEY_ID /
AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN) or a configured AWS profile.
"""

import dataclasses
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.config import load_config
from backend.coordinator import (
    _call_bedrock_if_configured,
    _validate_bedrock_spec,
    coordinate_natural_language,
)

SYNTHETIC_MEMBERS = [
    {"id": "mem-test-1", "name": "Alex", "role": "Admin"},
    {"id": "mem-test-2", "name": "Sam", "role": "Parent"},
    {"id": "mem-test-3", "name": "Kid", "role": "Child"},
]

INSTRUCTION = "Find someone to handle grocery shopping on Friday."
REFERENCE_DATE = "2026-12-20"  # Sunday -> Friday resolves to 2026-12-25


def _context() -> dict:
    return {
        "referenceDate": REFERENCE_DATE,
        "members": [
            {"id": m["id"], "name": m["name"], "role": m["role"]}
            for m in SYNTHETIC_MEMBERS
        ],
        "eventsOnDate": [],
        "personalSchedulesSummary": [],
    }


def main() -> int:
    cfg = load_config()
    print("=" * 60)
    print("GharWise Live Bedrock Verification (read-only)")
    print("=" * 60)
    print(f"GHARWISE_MODE          : {cfg.mode}")
    print(f"AWS_REGION             : {cfg.aws_region}")
    print(f"BEDROCK_MODEL_ID       : {cfg.bedrock_model_id or '(unset)'}")
    print(f"BEDROCK_ENABLED (env)  : {cfg.bedrock_enabled}")
    print(f"is_bedrock_configured  : {cfg.is_bedrock_configured}")
    print()

    if not cfg.bedrock_model_id:
        print("FAIL: BEDROCK_MODEL_ID is not configured.")
        return 2

    # Force the flag on for this verification run only — we are testing the
    # AWS invocation path itself, not the deployment flag.
    test_cfg = dataclasses.replace(cfg, bedrock_enabled=True)

    print("Calling Bedrock Converse API ...")
    try:
        spec = _call_bedrock_if_configured(
            INSTRUCTION,
            _context(),
            test_cfg,
            SYNTHETIC_MEMBERS,
            [],
            REFERENCE_DATE,
        )
    except Exception as exc:  # defensive: _call_bedrock should already swallow
        print(f"UNEXPECTED EXCEPTION escaped _call_bedrock_if_configured: {exc!r}")
        return 3

    print()
    if spec is None:
        print(
            "RESULT: Bedrock call returned None "
            "(unavailable, error, malformed output, or rejected spec)."
        )
        print("Deterministic fallback is active — coordinator remains functional.")
        return 1

    print("RESULT: Bedrock responded and spec VALIDATED.")
    print(json.dumps(spec, indent=2))

    # End-to-end: full coordinator path with Bedrock enabled
    state = {
        "members": SYNTHETIC_MEMBERS,
        "events": [],
        "personalSchedules": [],
        "bills": [],
    }
    res = coordinate_natural_language(INSTRUCTION, state, REFERENCE_DATE, test_cfg)
    print()
    print(f"coordinate_natural_language -> engine={res.get('engine')} "
          f"intent={res.get('intent')} requiresConfirmation={res.get('requiresConfirmation')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
