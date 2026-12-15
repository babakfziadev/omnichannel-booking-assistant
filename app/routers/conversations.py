from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Conversation, Customer, Message, OperatorNotification
from app.schemas import (
    ConversationStatus,
    MessageResponse,
    OperatorNotificationResponse,
)

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations & Operator"])


class OperatorReplyRequest(BaseModel):
    message: str = Field(min_length=1)
    staff_id: int | None = None
    resolve_handoff: bool = False


class ConversationStatusUpdate(BaseModel):
    status: ConversationStatus
    assigned_staff_id: int | None = None


@router.get("")
def list_conversations(
    business_id: int = Query(default=1, ge=1),
    status: ConversationStatus | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(Conversation).filter(Conversation.business_id == business_id)
    if status:
        query = query.filter(Conversation.status == status)

    conversations = query.order_by(Conversation.last_message_at.desc()).all()
    result: list[dict[str, Any]] = []
    for conv in conversations:
        customer = db.query(Customer).filter(Customer.id == conv.customer_id).first()
        result.append(
            {
                "id": conv.id,
                "business_id": conv.business_id,
                "customer_id": conv.customer_id,
                "customer_name": customer.full_name if customer else None,
                "channel": customer.channel if customer else None,
                "external_user_id": customer.external_user_id if customer else None,
                "assigned_staff_id": conv.assigned_staff_id,
                "status": conv.status,
                "context_json": conv.context_json,
                "last_message_at": conv.last_message_at,
            }
        )
    return result


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
def get_conversation_messages(
    conversation_id: int,
    db: Session = Depends(get_db),
) -> list[MessageResponse]:
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )
    return [MessageResponse.model_validate(msg) for msg in messages]


@router.post("/{conversation_id}/reply")
def send_operator_reply(
    conversation_id: int,
    payload: OperatorReplyRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    customer = db.query(Customer).filter(Customer.id == conv.customer_id).first()
    channel = customer.channel if customer else "webchat"
    now = datetime.now(timezone.utc)

    msg = Message(
        business_id=conv.business_id,
        conversation_id=conv.id,
        direction="outbound_operator",
        channel=channel,
        content=payload.message.strip(),
        created_at=now,
    )
    db.add(msg)
    conv.last_message_at = now
    if payload.staff_id is not None:
        conv.assigned_staff_id = payload.staff_id
    if payload.resolve_handoff:
        conv.status = "ai_active"

    db.commit()
    db.refresh(msg)
    return {
        "status": "sent",
        "message_id": msg.id,
        "conversation_id": conv.id,
        "conversation_status": conv.status,
    }


@router.patch("/{conversation_id}/status")
def update_conversation_status(
    conversation_id: int,
    payload: ConversationStatusUpdate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    conv.status = payload.status
    if payload.assigned_staff_id is not None:
        conv.assigned_staff_id = payload.assigned_staff_id
    db.commit()
    return {"id": conv.id, "status": conv.status, "assigned_staff_id": conv.assigned_staff_id}


@router.get("/notifications/list", response_model=list[OperatorNotificationResponse])
def list_notifications(
    business_id: int = Query(default=1, ge=1),
    unread_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[OperatorNotificationResponse]:
    query = db.query(OperatorNotification).filter(OperatorNotification.business_id == business_id)
    if unread_only:
        query = query.filter(OperatorNotification.is_read.is_(False))

    items = query.order_by(OperatorNotification.created_at.desc()).all()
    return [OperatorNotificationResponse.model_validate(n) for n in items]


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    notif = db.query(OperatorNotification).filter(OperatorNotification.id == notification_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")

    notif.is_read = True
    db.commit()
    return {"id": notif.id, "is_read": notif.is_read}