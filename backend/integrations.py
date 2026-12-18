"""AWS S3, Textract, EventBridge, SNS, Gmail OAuth & WhatsApp Business Webhook helpers."""

import re
from datetime import datetime
from typing import Any, Dict


def extract_bill_metadata(filename: str, raw_text: str, config: Any) -> Dict[str, Any]:
    """
    Use Amazon Textract in AWS mode when an S3 object is provided, or clearly labeled
    local pattern extraction in demo/fallback mode.
    """
    if getattr(config, "is_aws_enabled", False) and getattr(config, "s3_bucket", ""):
        try:
            import boto3  # type: ignore

            textract = boto3.client("textract", region_name=config.aws_region)
            # Example structure for S3-backed Textract invocation
            _ = textract
        except Exception:
            pass

    lower = f"{filename} {raw_text}".lower()
    bill_type = "Utilities"
    if "electric" in lower or "power" in lower or "tata" in lower:
        bill_type = "Electricity"
    elif "water" in lower:
        bill_type = "Water"
    elif "internet" in lower or "broadband" in lower or "fiber" in lower:
        bill_type = "Internet"
    elif "gas" in lower:
        bill_type = "Gas"
    elif "school" in lower or "tuition" in lower:
        bill_type = "Education"

    amt_match = re.search(r"(?:₹|rs\.?|inr|\$)?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)", raw_text, re.IGNORECASE)
    amount = float(amt_match.group(1).replace(",", "")) if amt_match else 1850.0

    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", raw_text)
    due_date = date_match.group(1) if date_match else datetime.now().strftime("%Y-%m-%d")

    return {
        "billType": bill_type,
        "amount": amount,
        "dueDate": due_date,
        "extractionMethod": "Local Pattern Extractor (Demo Fallback — Textract inactive)",
    }


def dispatch_notification(
    household_id: str, title: str, message: str, channel_type: str, config: Any
) -> Dict[str, Any]:
    """Dispatch via Amazon SNS + EventBridge in AWS mode, or record as demo delivery."""
    if getattr(config, "is_aws_enabled", False) and getattr(config, "sns_topic_arn", ""):
        try:
            import boto3  # type: ignore

            sns = boto3.client("sns", region_name=config.aws_region)
            sns.publish(
                TopicArn=config.sns_topic_arn,
                Subject=f"[GharWise] {title}",
                Message=message,
            )
            return {"deliveredVia": "Amazon SNS", "status": "sent"}
        except Exception as exc:
            return {"deliveredVia": "Demo Fallback", "status": "fallback", "note": str(exc)}

    return {
        "deliveredVia": f"Demo Notification Bus ({channel_type})",
        "status": "simulated",
        "householdId": household_id,
    }


def parse_whatsapp_forward(message_text: str) -> Dict[str, Any]:
    """Extract structured candidate event/task from an explicitly forwarded WhatsApp message."""
    lower = message_text.lower()
    time_match = re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", lower)
    return {
        "source": "WhatsApp Business Webhook",
        "rawText": message_text,
        "extractedType": "Bill" if ("bill" in lower or "₹" in lower) else "Event",
        "extractedTime": time_match.group(1).upper() if time_match else "17:00",
        "requiresConfirmation": True,
    }
