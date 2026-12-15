from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class InboundMessage:
    """Normalized representation of an incoming message from any channel."""

    channel: str
    business_slug: str
    external_user_id: str
    customer_name: str | None
    text: str
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class OutboundMessage:
    """Normalized representation of a reply payload formatted for a channel."""

    channel: str
    external_user_id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseChannelAdapter(ABC):
    """Contract for parsing channel webhooks and formatting outbound responses."""

    channel_name: str

    @abstractmethod
    def parse_inbound(self, payload: dict[str, Any]) -> InboundMessage | None:
        """Parse a raw webhook or chat payload into an InboundMessage."""

    @abstractmethod
    def format_outbound(
        self,
        external_user_id: str,
        reply_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> OutboundMessage:
        """Format an assistant response for delivery on this channel."""