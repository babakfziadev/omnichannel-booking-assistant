from typing import Any, Literal, TypedDict


IntentType = Literal[
    "book_appointment",
    "check_slots",
    "cancel_booking",
    "human_handoff",
    "general_inquiry",
]


class AgentState(TypedDict, total=False):
    business_id: int
    conversation_id: int
    customer_id: int
    channel: str
    conversation_status: str
    user_message: str
    history: list[dict[str, str]]
    context: dict[str, Any]
    intent: IntentType
    extracted_slots: dict[str, Any]
    available_slots: list[dict[str, Any]]
    booking_result: dict[str, Any] | None
    requires_handoff: bool
    handoff_reason: str | None
    reply_text: str