from typing import Any

from app.channels.base import BaseChannelAdapter, InboundMessage, OutboundMessage


class WhatsAppChannelAdapter(BaseChannelAdapter):
    """Adapter for WhatsApp Cloud API webhook payloads."""

    channel_name = "whatsapp"

    def parse_inbound(self, payload: dict[str, Any]) -> InboundMessage | None:
        business_slug = str(payload.get("business_slug") or "iran-skin-clinic").strip()

        # Support simplified test payloads as well as Meta WhatsApp Cloud API format.
        if "from" in payload and ("text" in payload or "message" in payload):
            text = str(payload.get("text") or payload.get("message") or "").strip()
            if not text:
                return None
            return InboundMessage(
                channel=self.channel_name,
                business_slug=business_slug,
                external_user_id=str(payload["from"]).strip(),
                customer_name=payload.get("customer_name"),
                text=text,
                raw_payload=payload,
            )

        entries = payload.get("entry")
        if not isinstance(entries, list) or not entries:
            return None

        changes = entries[0].get("changes")
        if not isinstance(changes, list) or not changes:
            return None

        value = changes[0].get("value") or {}
        messages = value.get("messages")
        if not isinstance(messages, list) or not messages:
            return None

        msg = messages[0]
        sender = msg.get("from")
        text_obj = msg.get("text") or {}
        body = text_obj.get("body")
        if not sender or not isinstance(body, str) or not body.strip():
            return None

        customer_name: str | None = None
        contacts = value.get("contacts")
        if isinstance(contacts, list) and contacts:
            profile = contacts[0].get("profile") or {}
            if isinstance(profile.get("name"), str) and profile["name"].strip():
                customer_name = profile["name"].strip()

        return InboundMessage(
            channel=self.channel_name,
            business_slug=business_slug,
            external_user_id=str(sender).strip(),
            customer_name=customer_name,
            text=body.strip(),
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
                "messaging_product": "whatsapp",
                "to": external_user_id,
                "type": "text",
                "text": {"body": reply_text},
                **(metadata or {}),
            },
        )