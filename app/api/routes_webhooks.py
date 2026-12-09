import logging
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.engine import Engine

from app.api.deps import get_engine
from app.domain.schemas import EventIn, EventOut
from app.core.config import SecuritySettings
from app.core.security import SignatureError, verify_signature
from app.services.ingest_service import ingest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])


async def require_signed_event(request: Request) -> EventIn:
    settings: SecuritySettings = request.app.state.security_settings
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.max_webhook_body_bytes:
                raise HTTPException(status_code=413, detail="webhook body too large")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid Content-Length") from exc

    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > settings.max_webhook_body_bytes:
            raise HTTPException(status_code=413, detail="webhook body too large")

    try:
        verify_signature(
            bytes(body),
            signature_header=request.headers.get("x-signature"),
            key_id=request.headers.get("x-key-id"),
            active_secrets=settings.hmac_secrets,
            tolerance_s=settings.hmac_tolerance_s,
        )
    except SignatureError as exc:
        source_ip = request.client.host if request.client else None
        event_id = None
        try:
            untrusted = json.loads(body)
            candidate = untrusted.get("event_id") if isinstance(untrusted, dict) else None
            if isinstance(candidate, str) and candidate.strip():
                event_id = candidate[:255]
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
        logger.warning(
            "webhook_signature_rejected",
            extra={
                "source_ip": source_ip,
                "event_id": event_id,
                "key_id": request.headers.get("x-key-id"),
                "reason": str(exc),
            },
        )
        raise HTTPException(status_code=401, detail="invalid webhook signature") from exc

    try:
        return EventIn.model_validate_json(bytes(body))
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


@router.post("/webhooks/calls", response_model=EventOut, status_code=200)
@router.post("/webhooks/call-status", response_model=EventOut, status_code=200, include_in_schema=False)
def receive_event(
    event: EventIn = Depends(require_signed_event),
    engine: Engine = Depends(get_engine),
) -> EventOut:
    duplicate = ingest(engine, event)
    return EventOut(
        event_id=event.event_id,
        call_id=event.call_id,
        status=event.status,
        timestamp=event.timestamp,
        duplicate=duplicate,
    )
