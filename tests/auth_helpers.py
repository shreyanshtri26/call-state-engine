import hashlib
import hmac
import json
import time
from typing import Any

TEST_SECRETS = {"k1": "old-test-secret", "k2": "new-test-secret"}


def sign_body(
    raw_body: bytes,
    *,
    key_id: str = "k2",
    secret: str | None = None,
    timestamp: int | None = None,
) -> dict[str, str]:
    timestamp = int(time.time()) if timestamp is None else timestamp
    secret = TEST_SECRETS[key_id] if secret is None else secret
    digest = hmac.new(
        secret.encode("utf-8"),
        str(timestamp).encode("ascii") + b"." + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return {"X-Key-Id": key_id, "X-Signature": f"t={timestamp},v1={digest}"}


def post_signed_event(client: Any, event: dict[str, Any], *, path: str = "/webhooks/calls"):
    body = json.dumps(event, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", **sign_body(body)}
    return client.post(path, content=body, headers=headers)
