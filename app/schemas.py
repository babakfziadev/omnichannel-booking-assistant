from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


ChannelName = Literal["webchat", "web", "whatsapp", "instagram"]
ConversationStatus = Literal[
    "ai_active",
    "waiting_slot_confirmation",
    "human_handoff",
    "closed",
]
BookingStatus = Literal["pending", "confirmed", "cancelled", "completed"]
MessageDirection = Literal["inbound", "outbound_ai", "outbound_operator"]
NotificationEventType = Literal[
    "new_handoff",
    "booking_created",
    "booking_cancelled",
    "inbound_message",
]


class WebChatRequest(BaseModel):
    business_slug: str = Field(default="iran-skin-clinic", min_length=1)
    user_id: str = Field(min_length=1)
    customer_name: str | None = None
    message: str = Field(min_length=1)
    provider_message_id: str | None = None


class WebhookResponse(BaseModel):
    status: str
    channel: str | None = None
    recipient_id: str | None = None
    reply: str | None = None
    reason: str | None = None
    event_id: str | None = None
    outbound_payload: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class SlotItem(BaseModel):
    staff_id: int
    staff_name: str
    service_id: int
    service_name: str
    start_at_utc: str
    end_at_utc: str
    start_local: str
    end_local: str


class BookingCreateRequest(BaseModel):
    business_id: int = 1
    customer_id: int
    staff_id: int
    service_id: int
    start_at: datetime
    conversation_id: int | None = None
    notes: str | None = None


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    customer_id: int
    staff_id: int
    service_id: int
    conversation_id: int | None = None
    start_at: datetime
    end_at: datetime
    status: str
    notes: str | None = None
    created_at: datetime | None = None


class ServiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    name: str
    duration_minutes: int
    price: Decimal
    is_active: bool


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    conversation_id: int
    direction: str
    channel: str
    provider_message_id: str | None = None
    content: str
    created_at: datetime


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    customer_id: int
    assigned_staff_id: int | None = None
    status: str
    context_json: dict[str, Any] = Field(default_factory=dict)
    last_message_at: datetime
    created_at: datetime


class OperatorNotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    conversation_id: int | None = None
    booking_id: int | None = None
    event_type: str
    payload_json: dict[str, Any] = Field(default_factory=dict)
    is_read: bool
    created_at: datetime


class RealtimeFeedResponse(BaseModel):
    business_id: int
    unread_notifications_count: int
    notifications: list[OperatorNotificationResponse] = Field(default_factory=list)
    active_handoff_conversations: list[dict[str, Any]] = Field(default_factory=list)