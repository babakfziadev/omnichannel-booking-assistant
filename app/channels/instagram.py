from typing import Any

from app.channels.base import BaseChannelAdapter, InboundMessage, OutboundMessage


class InstagramChannelAdapter(BaseChannelAdapter):
    """Adapter for Instagram Messaging webhook payloads."""

    channel_name = "instagram"

    def parse_inbound(self, payload: dict[str, Any]) -> InboundMessage | None:
        # Support both Meta webhook envelope format and simplified test payloads.
        business_slug = str(payload.get("business_slug") or "iran-skin-clinic").strip()

        if "sender_id" in payload and ("text" in payload or "message" in payload):
            text = str(payload.get("text") or payload.get("message") or "").strip()
            if not text:
                return None
            return InboundMessage(
                channel=self.channel_name,
                business_slug=business_slug,
                external_user_id=str(payload["sender_id"]).strip(),
                customer_name=payload.get("customer_name"),
                text=text,
                raw_payload=payload,
            )

        entries = payload.get("entry")
        if not isinstance(entries, list) or not entries:
            return None

        messaging_events = entries[0].get("messaging")
        if not isinstance(messaging_events, list) or not messaging_events:
            return None

        event = messaging_events[0]
        sender = event.get("sender") or {}
        message = event.get("message") or {}

        sender_id = sender.get("id")
        text = message.get("text")
        if not sender_id or not isinstance(text, str) or not text.strip():
            return None

        return InboundMessage(
            channel=self.channel_name,
            business_slug=business_slug,
            external_user_id=str(sender_id).strip(),
            customer_name=None,
            text=text.strip(),
            raw_payload=payload,
        )

    def format_outbound(
        self,
        external_user_id: str,
        reply_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> OutboundMessage:
        return OutboundMessage(
            channel=self.channel_name,
            external_user_id=external_user_id,
            text=reply_text,
            metadata={
                "recipient": {"id": external_user_id},
                "message": {"text": reply_text},
                **(metadata or {}),
            },
        )