import os
import json
from dataclasses import dataclass

DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/call_state"


def database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


@dataclass(frozen=True)
class SecuritySettings:
    hmac_secrets: dict[str, str]
    hmac_tolerance_s: int = 300
    max_webhook_body_bytes: int = 1_048_576


def load_security_settings() -> SecuritySettings:
    raw_secrets = os.environ.get("WEBHOOK_HMAC_SECRETS", "{}")
    try:
        secrets = json.loads(raw_secrets)
    except json.JSONDecodeError as exc:
        raise ValueError("WEBHOOK_HMAC_SECRETS must be a JSON object") from exc
    if not isinstance(secrets, dict) or any(
        not isinstance(key, str) or not key or not isinstance(value, str) or not value
        for key, value in secrets.items()
    ):
        raise ValueError("WEBHOOK_HMAC_SECRETS must map non-empty key IDs to non-empty secrets")

    tolerance = int(os.environ.get("WEBHOOK_HMAC_TOLERANCE_SECONDS", "300"))
    body_limit = int(os.environ.get("WEBHOOK_MAX_BODY_BYTES", "1048576"))
    if tolerance <= 0 or body_limit <= 0:
        raise ValueError("HMAC tolerance and webhook body limit must be positive")
    return SecuritySettings(secrets, tolerance, body_limit)
