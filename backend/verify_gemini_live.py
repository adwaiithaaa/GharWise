"""
Live Gemini smoke test for GharWise intent extraction — READ-ONLY.

- Uses the real GeminiProvider from backend.llm_providers via make_provider().
- Uses LLM_PROVIDER / LLM_MODEL from environment (defaults: gemini /
  gemini-3.5-flash-lite) and GEMINI_API_KEY from the environment.
- Synthetic household data only. NO DynamoDB access, NO event/task/
  suggestion creation, NO household actions, NO credential printing.
- Times each call and reports classified intents + validation results.

Run:
    python backend/verify_gemini_live.py            # live calls
    python backend/verify_gemini_live.py --bad-key  # real API failure -> fallback check
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if "--bad-key" in sys.argv:
    # Force a real authentication failure against the live API.
    os.environ["GEMINI_API_KEY"] = "invalid-key-for-fallback-test"

from backend.config import load_config  # noqa: E402
from backend.coordinator import coordinate_natural_language  # noqa: E402
from backend.llm_providers import make_provider  # noqa: E402

MEMBERS = [
    {"id": "mem-a", "name": "Alex", "role": "Admin"},
    {"id": "mem-b", "name": "Sam", "role": "Parent"},
    {"id": "mem-c", "name": "Kid", "role": "Child"},
]

EVENTS = [
    {
        "id": "evt-dentist",
        "householdId": "hh-test",
        "title": "Dentist Appointment",
        "memberId": "mem-a",
        "assignedToId": "mem-a",
        "date": "2026-12-25",
        "startTime": "10:00",
        "endTime": "11:00",
        "category": "Appointment",
        "recurrence": "none",
        "reminderMinutes": 15,
        "visibility": "full",
        "status": "Confirmed",
    }
]

SCHEDULES = [
    {
        "id": "s-dad-fri",
        "householdId": "hh-test",
        "memberId": "mem-b",
        "title": "Free Friday evening",
        "category": "Personal",
        "entryType": "available",
        "date": "2026-12-25",
        "startTime": "17:00",
        "endTime": "20:00",
        "isRecurring": False,
        "weekdays": [],
        "startDate": "2026-12-25",
        "visibility": "full",
    }
]

STATE = {
    "members": MEMBERS,
    "events": EVENTS,
    "personalSchedules": SCHEDULES,
    "bills": [],
}

INSTRUCTIONS = [
    "Who should handle grocery shopping this Friday?",
    "Find someone to pick up Dad on Friday.",
    "Find another time for the dentist appointment.",
]

REFERENCE_DATE = "2026-12-20"  # Sunday; Friday -> 2026-12-25


def main() -> int:
    cfg = load_config()
    print("=" * 64)
    print("GharWise Live Gemini Smoke Test (read-only, synthetic data)")
    print("=" * 64)
    print(f"LLM_PROVIDER : {getattr(cfg, 'llm_provider', '(unset)')}")
    print(f"LLM_MODEL    : {getattr(cfg, 'llm_model', '(unset)')}")
    print(f"GEMINI_API_KEY present: {'yes' if os.environ.get('GEMINI_API_KEY') else 'NO'}")
    print()

    provider = make_provider(cfg)
    print(f"make_provider -> {type(provider).__name__ if provider else 'None'}")
    if provider is None:
        print("FAIL: no provider configured.")
        return 2

    failures = 0
    for instruction in INSTRUCTIONS:
        print("-" * 64)
        print(f"INSTRUCTION : {instruction}")
        start = time.monotonic()
        try:
            res = coordinate_natural_language(
                instruction, STATE, REFERENCE_DATE, cfg
            )
            elapsed = time.monotonic() - start
        except Exception as exc:
            elapsed = time.monotonic() - start
            print(f"  EXCEPTION  : {type(exc).__name__}: {str(exc)[:200]}")
            failures += 1
            continue
        print(f"  latency    : {elapsed:.2f}s")
        print(f"  engine     : {res.get('engine')}")
        print(f"  intent     : {res.get('intent')}")
        print(f"  requiresConfirmation: {res.get('requiresConfirmation')}")
        print(f"  recommendedMemberId: {res.get('recommendedMemberId')}")
        pa = res.get("proposedAction") or {}
        print(f"  proposedAction.type: {pa.get('type')}")
        recs = res.get("recommendations") or []
        print(f"  recommendations: {len(recs)}")
        for r in recs[:3]:
            print(
                f"    - {r.get('memberName')} state={r.get('availabilityState')} "
                f"score={r.get('score')} action={ (r.get('action') or {}).get('type') }"
            )
        reply = (res.get("reply") or "")[:160]
        print(f"  reply      : {reply}")
        if res.get("engine") == "deterministic-nlp-fallback" and "--bad-key" not in sys.argv:
            print("  NOTE       : fell back to deterministic (LLM unavailable or rejected)")
            failures += 1

    print("-" * 64)
    print(f"DONE. failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
