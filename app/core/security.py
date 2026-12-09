import hashlib
import hmac
import re
import time
from collections.abc import Mapping

_HEX_SIGNATURE = re.compile(r"^[0-9a-fA-F]{64}$")


class SignatureError(ValueError):
    pass


def verify_signature(
    raw_body: bytes,
    *,
    signature_header: str | None,
    key_id: str | None,
    active_secrets: Mapping[str, str],
    tolerance_s: int,
    now: int | None = None,
) -> None:
    if not signature_header or not key_id:
        raise SignatureError("missing signature or key ID")

    parts: dict[str, str] = {}
    try:
        for component in signature_header.split(","):
            name, value = component.strip().split("=", 1)
            if name in parts:
                raise ValueError("duplicate signature field")
            parts[name] = value
        if set(parts) != {"t", "v1"}:
            raise ValueError("unexpected signature field")
        timestamp = int(parts["t"])
        supplied = parts["v1"]
    except (KeyError, ValueError) as exc:
        raise SignatureError("malformed signature header") from exc

    if not _HEX_SIGNATURE.fullmatch(supplied):
        raise SignatureError("malformed signature digest")
    current_time = int(time.time()) if now is None else now
    if abs(current_time - timestamp) > tolerance_s:
        raise SignatureError("stale signature")
    if not active_secrets:
        raise SignatureError("no webhook signing keys configured")

    known_key = key_id in active_secrets
    secrets = [active_secrets[key_id]] if known_key else list(active_secrets.values())
    signed = str(timestamp).encode("ascii") + b"." + raw_body
    matched = False
    for secret in secrets:
        expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
        matched = hmac.compare_digest(expected, supplied.lower()) or matched
    if not known_key:
        raise SignatureError("unknown signing key ID")
    if not matched:
        raise SignatureError("signature mismatch")
