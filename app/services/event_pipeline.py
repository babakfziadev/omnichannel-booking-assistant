from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import Conversation, OperatorNotification


class EventPipeline:
    """Centralizes domain event recording for operator notifications and live feed consumers."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def record_notification(
        self,
        business_id: int,
        event_type: str,
        payload: dict[str, Any] | None = None,
        conversation_id: int | None = None,
        booking_id: int | None = None,
        commit: bool = False,
    ) -> OperatorNotification:
        notification = OperatorNotification(
            business_id=business_id,
            conversation_id=conversation_id,
            booking_id=booking_id,
            event_type=event_type,
            payload_json=payload or {},
            is_read=False,
            created_at=datetime.now(timezone.utc),
        )
        self.db.add(notification)
        if commit:
            self.db.commit()
            self.db.refresh(notification)
        else:
            self.db.flush()
        return notification

    def emit_handoff(
        self,
        business_id: int,
        conversation_id: int,
        customer_id: int,
        channel: str,
        reason: str = "Escalated to operator.",
        commit: bool = False,
    ) -> OperatorNotification:
        return self.record_notification(
            business_id=business_id,
            conversation_id=conversation_id,
            event_type="new_handoff",
            payload={
                "channel": channel,
                "customer_id": customer_id,
                "reason": reason,
            },
            commit=commit,
        )

    def emit_booking_created(
        self,
        business_id: int,
        booking_result: dict[str, Any],
        conversation_id: int | None = None,
        commit: bool = False,
    ) -> OperatorNotification:
        booking_id = booking_result.get("booking_id")
        return self.record_notification(
            business_id=business_id,
            conversation_id=conversation_id,
            booking_id=booking_id,
            event_type="booking_created",
            payload=booking_result,
            commit=commit,
        )

    def emit_booking_cancelled(
        self,
        business_id: int,
        booking_id: int,
        conversation_id: int | None = None,
        extra_payload: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> OperatorNotification:
        payload = {"booking_id": booking_id, "status": "cancelled"}
        if extra_payload:
            payload.update(extra_payload)
        return self.record_notification(
            business_id=business_id,
            conversation_id=conversation_id,
            booking_id=booking_id,
            event_type="booking_cancelled",
            payload=payload,
            commit=commit,
        )

    def get_live_snapshot(
        self,
        business_id: int,
        unread_only: bool = True,
        limit: int = 20,
    ) -> dict[str, Any]:
        notif_query = self.db.query(OperatorNotification).filter(
            OperatorNotification.business_id == business_id
        )
        if unread_only:
            notif_query = notif_query.filter(OperatorNotification.is_read.is_(False))

        notifications = (
            notif_query.order_by(OperatorNotification.created_at.desc())
            .limit(limit)
            .all()
        )
        handoffs = (
            self.db.query(Conversation)
            .filter(
                Conversation.business_id == business_id,
                Conversation.status == "human_handoff",
            )
            .order_by(Conversation.last_message_at.desc())
            .all()
        )

        return {
            "business_id": business_id,
            "unread_notifications_count": len(notifications),
            "notifications": [
                {
                    "id": n.id,
                    "business_id": n.business_id,
                    "conversation_id": n.conversation_id,
                    "booking_id": n.booking_id,
                    "event_type": n.event_type,
                    "payload_json": n.payload_json,
                    "is_read": n.is_read,
                    "created_at": n.created_at,
                }
                for n in notifications
            ],
            "active_handoff_conversations": [
                {
                    "id": c.id,
                    "customer_id": c.customer_id,
                    "assigned_staff_id": c.assigned_staff_id,
                    "last_message_at": c.last_message_at,
                }
                for c in handoffs
            ],
        }