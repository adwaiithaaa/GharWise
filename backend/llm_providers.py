"""Provider-specific intent extraction. Providers return untrusted JSON data;
the coordinator applies the shared validator before using any extracted intent.
"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol


SYSTEM_PROMPT = (
    "You extract household coordination intent only. Return one JSON object. "
    'Schema: {"intent":"assign_task|reschedule_event|create_event|bill_lookup|schedule_summary|general_question", '
    '"taskTitle":string|null,"memberName":string|null,"beneficiaryName":string|null,'
    '"eventTitle":string|null,"date":"YYYY-MM-DD"|null,"startTime":"HH:MM"|null,'
    '"endTime":"HH:MM"|null,"count":integer|null,"explanation":string|null}. '
    "Classify requests to arrange, assign, find someone for, or handle household chores, errands, "
    "shopping, pickups, and other responsibilities as assign_task. A new calendar appointment "
    "with a specific event/activity and time is create_event. Grocery shopping as a responsibility "
    "is a task, not a calendar event. Rescheduling refers to an existing event. "
    "Do not infer availability, scores, member ids, or take action. "
    "Only use member names given in householdContext.members; use null for unknown fields."
)


class IntentProvider(Protocol):
    def extract(self, instruction: str, context: dict[str, Any]) -> Any: ...


class GeminiProvider:
    def __init__(self, model: str):
        self.model = model

    def extract(self, instruction: str, context: dict[str, Any]) -> Any:
        from google import genai
        from google.genai import types

        schema = {
            "type": "OBJECT",
            "properties": {
                "intent": {"type": "STRING", "enum": ["assign_task", "reschedule_event", "create_event", "bill_lookup", "schedule_summary", "general_question"]},
                **{key: {"type": "STRING", "nullable": True} for key in ("taskTitle", "memberName", "beneficiaryName", "eventTitle", "date", "startTime", "endTime", "explanation")},
                "count": {"type": "INTEGER", "nullable": True},
            },
            "required": ["intent", "taskTitle", "memberName", "beneficiaryName", "eventTitle", "date", "startTime", "endTime", "count", "explanation"],
        }
        client = genai.Client()
        response = client.models.generate_content(
            model=self.model,
            contents=json.dumps({"instruction": instruction, "householdContext": context}),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.1,
                max_output_tokens=600,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        text = getattr(response, "text", None)
        if not text:
            return None
        return json.loads(text)


class BedrockProvider:
    def __init__(self, model: str, region: str):
        self.model = model
        self.region = region

    def extract(self, instruction: str, context: dict[str, Any]) -> Any:
        import boto3

        response = boto3.client("bedrock-runtime", region_name=self.region).converse(
            modelId=self.model,
            system=[{"text": SYSTEM_PROMPT}],
            messages=[{"role": "user", "content": [{"text": json.dumps({"instruction": instruction, "householdContext": context})}]}],
            inferenceConfig={"temperature": 0.1, "maxTokens": 600},
        )
        text = response["output"]["message"]["content"][0]["text"]
        match = re.search(r"\{.*\}", text, re.DOTALL)
        return json.loads(match.group(0)) if match else None


def make_provider(config: Any) -> IntentProvider | None:
    provider = getattr(config, "llm_provider", None)
    if provider is None:
        provider = "bedrock" if getattr(config, "is_bedrock_configured", False) else ""
    model = getattr(config, "llm_model", "") or "gemini-3.5-flash-lite"
    if provider == "gemini":
        return GeminiProvider(model)
    if provider == "bedrock" and getattr(config, "is_bedrock_configured", False):
        return BedrockProvider(getattr(config, "bedrock_model_id", "") or model, config.aws_region)
    return None
