from typing import Any

from app.channels.base import BaseChannelAdapter, InboundMessage, OutboundMessage


class WebChannelAdapter(BaseChannelAdapter):
    """Adapter for web chat widget and direct API clients."""

    channel_name = "web"

    def parse_inbound(self, payload: dict[str, Any]) -> InboundMessage | None:
        text = (payload.get("message") or payload.get("text") or "").strip()
        if not text:
            return None

        external_user_id = str(
            payload.get("user_id")
            or payload.get("session_id")
            or payload.get("external_user_id")
            or "web-anonymous"
        ).strip()
        business_slug = str(payload.get("business_slug") or "iran-skin-clinic").strip()
        customer_name = payload.get("customer_name")
        if customer_name is not None:
            customer_name = str(customer_name).strip() or None

        return InboundMessage(
            channel=self.channel_name,
            business_slug=business_slug,
            external_user_id=external_user_id,
            customer_name=customer_name,
            text=text,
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
            metadata=metadata or {},
        )