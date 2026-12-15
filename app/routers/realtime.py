from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Conversation, OperatorNotification

router = APIRouter(prefix="/api/v1/realtime", tags=["Realtime & Live Feed"])


@router.get("/feed")
def get_live_feed(
    business_id: int = Query(default=1, ge=1),
    unread_only: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    notif_query = db.query(OperatorNotification).filter(
        OperatorNotification.business_id == business_id
    )
    if unread_only:
        notif_query = notif_query.filter(OperatorNotification.is_read.is_(False))

    notifications = notif_query.order_by(OperatorNotification.created_at.desc()).limit(20).all()
    handoffs = (
        db.query(Conversation)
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
                "conversation_id": n.conversation_id,
                "booking_id": n.booking_id,
                "event_type": n.event_type,
                "payload_json": n.payload_json,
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