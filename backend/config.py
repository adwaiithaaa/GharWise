import os
from dataclasses import dataclass
from typing import List

try:
    from dotenv import load_dotenv  # type: ignore

    _BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
    _ROOT_DIR = os.path.dirname(_BACKEND_DIR)
    load_dotenv(os.path.join(_ROOT_DIR, ".env"))
    load_dotenv(os.path.join(_BACKEND_DIR, ".env"))
except Exception:
    pass


@dataclass(frozen=True)
class AppConfig:
    mode: str
    aws_region: str
    dynamodb_table: str
    s3_bucket: str
    bedrock_model_id: str
    cognito_user_pool_id: str
    eventbridge_bus: str
    sns_topic_arn: str
    frontend_url: str
    token_encryption_key: str
    # Google Gmail OAuth 2.0
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str
    gmail_pubsub_topic: str
    # WhatsApp Business Cloud API
    whatsapp_verify_token: str
    whatsapp_access_token: str
    whatsapp_phone_number_id: str
    whatsapp_app_secret: str
    whatsapp_graph_version: str
    # Additional AWS deployment fields with backwards-compatible defaults
    bedrock_enabled: bool = False
    cognito_app_client_id: str = ""
    cors_allowed_origins: str = ""
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"

    @property
    def is_aws_enabled(self) -> bool:
        return self.mode.lower() == "aws" and bool(self.dynamodb_table)

    @property
    def is_bedrock_configured(self) -> bool:
        return self.is_aws_enabled and self.bedrock_enabled and bool(self.bedrock_model_id)

    @property
    def is_s3_bills_configured(self) -> bool:
        return self.is_aws_enabled and bool(self.s3_bucket)

    @property
    def allowed_origins_list(self) -> List[str]:
        raw = self.cors_allowed_origins or self.frontend_url
        origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
        return origins or ["http://localhost:5173"]

    @property
    def is_gmail_oauth_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.google_redirect_uri)

    @property
    def is_whatsapp_configured(self) -> bool:
        return bool(
            self.whatsapp_verify_token
            and self.whatsapp_access_token
            and self.whatsapp_phone_number_id
        )


def load_config() -> AppConfig:
    aws_region = (
        os.getenv("AWS_REGION")
        or os.getenv("AWS_DEFAULT_REGION")
        or "ap-south-1"
    ).strip() or "ap-south-1"
    return AppConfig(
        mode=os.getenv("GHARWISE_MODE", "demo"),
        aws_region=aws_region,
        dynamodb_table=os.getenv("DYNAMODB_TABLE_NAME", ""),
        s3_bucket=os.getenv("S3_DOCUMENTS_BUCKET", ""),
        bedrock_model_id=os.getenv("BEDROCK_MODEL_ID", ""),
        bedrock_enabled=os.getenv("BEDROCK_ENABLED", "").lower() == "true",
        llm_provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower() or "gemini",
        llm_model=os.getenv("LLM_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        cognito_user_pool_id=os.getenv("COGNITO_USER_POOL_ID", ""),
        cognito_app_client_id=os.getenv("COGNITO_APP_CLIENT_ID", ""),
        eventbridge_bus=os.getenv("EVENTBRIDGE_BUS_NAME", ""),
        sns_topic_arn=os.getenv("SNS_NOTIFICATIONS_TOPIC_ARN", ""),
        frontend_url=os.getenv("FRONTEND_URL", "http://localhost:5173"),
        cors_allowed_origins=os.getenv("CORS_ALLOWED_ORIGINS", ""),
        token_encryption_key=os.getenv("GHARWISE_TOKEN_ENCRYPTION_KEY", ""),
        google_client_id=os.getenv("GOOGLE_OAUTH_CLIENT_ID", ""),
        google_client_secret=os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", ""),
        google_redirect_uri=os.getenv(
            "GOOGLE_OAUTH_REDIRECT_URI",
            "http://localhost:8000/api/integrations/gmail/callback",
        ),
        gmail_pubsub_topic=os.getenv("GMAIL_PUBSUB_TOPIC", ""),
        whatsapp_verify_token=os.getenv("WHATSAPP_VERIFY_TOKEN", ""),
        whatsapp_access_token=os.getenv("WHATSAPP_ACCESS_TOKEN", ""),
        whatsapp_phone_number_id=os.getenv("WHATSAPP_PHONE_NUMBER_ID", ""),
        whatsapp_app_secret=os.getenv("WHATSAPP_APP_SECRET", ""),
        whatsapp_graph_version=os.getenv("WHATSAPP_GRAPH_API_VERSION", "v21.0"),
    )
