from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.agent.graph import build_agent_graph
from app.channels.base import InboundMessage, OutboundMessage
from app.channels.instagram import InstagramChannelAdapter
from app.channels.webchat import WebChannelAdapter
from app.channels.whatsapp import WhatsAppChannelAdapter
from app.models import Business, Conversation, Customer, Message
from app.services.event_pipeline import EventPipeline


class ChatService:
    """Coordinates inbound channel messages, persistence, and LangGraph execution."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.events = EventPipeline(db)
        self.adapters = {
            "webchat": WebChannelAdapter(),
            "web": WebChannelAdapter(),
            "instagram": InstagramChannelAdapter(),
            "whatsapp": WhatsAppChannelAdapter(),
        }

    def get_adapter(self, channel: str):
        adapter = self.adapters.get(channel)
        if not adapter:
            raise ValueError(f"Unsupported channel: {channel}")
        return adapter

    def _resolve_business(self, business_slug: str) -> Business:
        business = (
            self.db.query(Business)
            .filter(Business.slug == business_slug, Business.is_active.is_(True))
            .first()
        )
        if not business:
            business = (
                self.db.query(Business)
                .filter(Business.is_active.is_(True))
                .first()
            )
        if not business:
            raise ValueError("No active business found in database.")
        return business

    def _get_or_create_customer(
        self,
        business_id: int,
        channel: str,
        external_user_id: str,
        customer_name: str | None = None,
    ) -> Customer:
        customer = (
            self.db.query(Customer)
            .filter(
                Customer.business_id == business_id,
                Customer.channel == channel,
                Customer.external_user_id == external_user_id,
            )
            .first()
        )
        if customer:
            if customer_name and not customer.full_name:
                customer.full_name = customer_name
            return customer

        customer = Customer(
            business_id=business_id,
            channel=channel,
            external_user_id=external_user_id,
            full_name=customer_name,
        )
        self.db.add(customer)
        self.db.flush()
        return customer

    def _get_or_create_conversation(
        self,
        business_id: int,
        customer_id: int,
    ) -> Conversation:
        conversation = (
            self.db.query(Conversation)
            .filter(
                Conversation.business_id == business_id,
                Conversation.customer_id == customer_id,
                Conversation.status != "closed",
            )
            .order_by(Conversation.id.desc())
            .first()
        )
        if conversation:
            return conversation

        conversation = Conversation(
            business_id=business_id,
            customer_id=customer_id,
            status="ai_active",
            context_json={},
        )
        self.db.add(conversation)
        self.db.flush()
        return conversation

    def _load_recent_history(self, conversation_id: int, limit: int = 10) -> list[dict[str, str]]:
        rows = (
            self.db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.id.desc())
            .limit(limit)
            .all()
        )
        rows.reverse()

        history: list[dict[str, str]] = []
        for row in rows:
            role = "user" if row.direction == "inbound" else "assistant"
            history.append({"role": role, "content": row.content})
        return history

    def _extract_provider_message_id(self, inbound: InboundMessage) -> str | None:
        raw = inbound.raw_payload or {}
        if isinstance(raw.get("provider_message_id"), str) and raw["provider_message_id"].strip():
            return raw["provider_message_id"].strip()
        if isinstance(raw.get("message_id"), str) and raw["message_id"].strip():
            return raw["message_id"].strip()
        return None

    def process_inbound(self, inbound: InboundMessage) -> OutboundMessage:
        """Persist inbound message, invoke the agent graph, save reply, and return formatted output."""
        adapter = self.get_adapter(inbound.channel)
        business = self._resolve_business(inbound.business_slug)
        customer = self._get_or_create_customer(
            business_id=business.id,
            channel=inbound.channel,
            external_user_id=inbound.external_user_id,
            customer_name=inbound.customer_name,
        )
        conversation = self._get_or_create_conversation(
            business_id=business.id,
            customer_id=customer.id,
        )

        history = self._load_recent_history(conversation.id, limit=10)
        now = datetime.now(timezone.utc)

        user_msg = Message(
            business_id=business.id,
            conversation_id=conversation.id,
            direction="inbound",
            channel=inbound.channel,
            provider_message_id=self._extract_provider_message_id(inbound),
            content=inbound.text,
            created_at=now,
        )
        self.db.add(user_msg)
        conversation.last_message_at = now
        self.db.flush()

        graph = build_agent_graph(self.db)
        state_input: dict[str, Any] = {
            "business_id": business.id,
            "conversation_id": conversation.id,
            "customer_id": customer.id,
            "channel": inbound.channel,
            "conversation_status": conversation.status,
            "user_message": inbound.text,
            "history": history,
            "context": dict(conversation.context_json or {}),
        }
        result = graph.invoke(state_input)

        reply_text = str(
            result.get("reply_text")
            or "Thank you for your message. Our team will assist you shortly."
        ).strip()

        updated_context = dict(conversation.context_json or {})
        if isinstance(result.get("context"), dict):
            updated_context.update(result["context"])
        if result.get("extracted_slots"):
            updated_context["last_slots"] = result["extracted_slots"]
        if result.get("intent"):
            updated_context["last_intent"] = result["intent"]
        if result.get("available_slots"):
            updated_context["last_available_slots"] = result["available_slots"]
        if result.get("booking_result"):
            updated_context["last_booking_result"] = result["booking_result"]

        conversation.context_json = updated_context

        if result.get("requires_handoff") or result.get("intent") == "human_handoff":
            conversation.status = "human_handoff"
            self.events.emit_handoff(
                business_id=business.id,
                conversation_id=conversation.id,
                customer_id=customer.id,
                channel=inbound.channel,
                reason=result.get("handoff_reason") or "Escalated to operator.",
            )
        elif result.get("available_slots") and not (
            result.get("booking_result") and result["booking_result"].get("ok")
        ):
            conversation.status = "waiting_slot_confirmation"
        elif conversation.status == "waiting_slot_confirmation" and (
            result.get("booking_result") and result["booking_result"].get("ok")
        ):
            conversation.status = "ai_active"

        booking_res = result.get("booking_result") or {}
        if booking_res.get("ok"):
            if booking_res.get("status") == "cancelled" and booking_res.get("booking_id") is not None:
                self.events.emit_booking_cancelled(
                    business_id=business.id,
                    booking_id=booking_res["booking_id"],
                    conversation_id=conversation.id,
                    extra_payload=booking_res,
                )
            else:
                self.events.emit_booking_created(
                    business_id=business.id,
                    booking_result=booking_res,
                    conversation_id=conversation.id,
                )

        reply_time = datetime.now(timezone.utc)
        assistant_msg = Message(
            business_id=business.id,
            conversation_id=conversation.id,
            direction="outbound_ai",
            channel=inbound.channel,
            content=reply_text,
            created_at=reply_time,
        )
        self.db.add(assistant_msg)
        conversation.last_message_at = reply_time
        self.db.commit()

        return adapter.format_outbound(
            external_user_id=inbound.external_user_id,
            reply_text=reply_text,
            metadata={
                "conversation_id": conversation.id,
                "customer_id": customer.id,
                "status": conversation.status,
                "intent": result.get("intent"),
            },
        )