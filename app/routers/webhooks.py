from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.channels.base import InboundMessage
from app.database import get_db
from app.models import Business, ProcessedWebhookEvent
from app.services.chat_service import ChatService

router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks & Webchat"])


class WebChatRequest(BaseModel):
    business_slug: str = Field(default="iran-skin-clinic")
    user_id: str = Field(min_length=1)
    customer_name: str | None = None
    message: str = Field(min_length=1)
    provider_message_id: str | None = None


def _extract_event_id(channel: str, payload: dict[str, Any]) -> str | None:
    if isinstance(payload.get("event_id"), str) and payload["event_id"].strip():
        return payload["event_id"].strip()
    if isinstance(payload.get("provider_message_id"), str) and payload["provider_message_id"].strip():
        return payload["provider_message_id"].strip()
    if isinstance(payload.get("message_id"), str) and payload["message_id"].strip():
        return payload["message_id"].strip()

    if channel == "whatsapp":
        entries = payload.get("entry") or []
        if entries:
            changes = entries[0].get("changes") or []
            if changes:
                messages = (changes[0].get("value") or {}).get("messages") or []
                if messages and messages[0].get("id"):
                    return str(messages[0]["id"]).strip()

    if channel == "instagram":
        entries = payload.get("entry") or []
        if entries:
            messaging = entries[0].get("messaging") or []
            if messaging and ((messaging[0].get("message") or {}).get("mid")):
                return str(messaging[0]["message"]["mid"]).strip()

    return None


def _record_event_if_new(
    db: Session,
    business_id: int,
    channel: str,
    event_id: str | None,
) -> bool:
    if not event_id:
        return True

    existing = (
        db.query(ProcessedWebhookEvent)
        .filter(
            ProcessedWebhookEvent.business_id == business_id,
            ProcessedWebhookEvent.channel == channel,
            ProcessedWebhookEvent.provider_event_id == event_id,
        )
        .first()
    )
    if existing:
        return False

    record = ProcessedWebhookEvent(
        business_id=business_id,
        channel=channel,
        provider_event_id=event_id,
        received_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    return True


@router.post("/webchat")
def handle_webchat(payload: WebChatRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    service = ChatService(db)
    adapter = service.get_adapter("webchat")
    raw_payload = payload.model_dump()
    inbound = adapter.parse_inbound(raw_payload)
    if not inbound:
        raise HTTPException(status_code=400, detail="Invalid or empty webchat payload.")

    business = service._resolve_business(inbound.business_slug)
    event_id = _extract_event_id("webchat", raw_payload)
    if not _record_event_if_new(db, business.id, "webchat", event_id):
        return {"status": "duplicate_ignored", "channel": "webchat", "event_id": event_id}

    try:
        outbound = service.process_inbound(inbound)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "status": "ok",
        "channel": outbound.channel,
        "recipient_id": outbound.external_user_id,
        "reply": outbound.text,
        "metadata": outbound.metadata,
    }


@router.get("/{channel}")
def verify_webhook(
    channel: str,
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    if channel not in ("whatsapp", "instagram"):
        raise HTTPException(status_code=404, detail="Unsupported webhook channel.")
    if hub_mode == "subscribe" and hub_challenge:
        return int(hub_challenge) if hub_challenge.isdigit() else hub_challenge
    return {
        "status": "webhook_ready",
        "channel": channel,
        "verify_token_received": bool(hub_verify_token),
    }


@router.post("/{channel}")
def handle_channel_webhook(
    channel: str,
    payload: dict[str, Any],
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if channel not in ("whatsapp", "instagram", "webchat"):
        raise HTTPException(status_code=400, detail=f"Unsupported channel: {channel}")

    service = ChatService(db)
    adapter = service.get_adapter(channel)
    inbound: InboundMessage | None = adapter.parse_inbound(payload)
    if not inbound:
        return {"status": "ignored", "reason": "No actionable message in payload."}

    business: Business = service._resolve_business(inbound.business_slug)
    event_id = _extract_event_id(channel, payload)
    if not _record_event_if_new(db, business.id, channel, event_id):
        return {"status": "duplicate_ignored", "channel": channel, "event_id": event_id}

    try:
        outbound = service.process_inbound(inbound)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "status": "ok",
        "channel": outbound.channel,
        "recipient_id": outbound.external_user_id,
        "reply": outbound.text,
        "outbound_payload": outbound.metadata,
        "metadata": outbound.metadata,
    }