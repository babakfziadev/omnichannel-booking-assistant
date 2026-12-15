import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.models import OperatorNotification


class ConnectionManager:
    """Manage active WebSocket connections scoped per business."""

    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, business_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[business_id].add(websocket)

    async def disconnect(self, business_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._connections.get(business_id)
            if conns and websocket in conns:
                conns.remove(websocket)
                if not conns:
                    self._connections.pop(business_id, None)

    async def broadcast_to_business(self, business_id: int, event_data: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._connections.get(business_id, set()))

        if not targets:
            return

        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(event_data)
            except Exception:
                stale.append(ws)

        if stale:
            async with self._lock:
                conns = self._connections.get(business_id)
                if conns:
                    for ws in stale:
                        conns.discard(ws)


connection_manager = ConnectionManager()


def record_operator_notification(
    db: Session,
    business_id: int,
    event_type: str,
    payload: dict[str, Any],
    conversation_id: int | None = None,
    booking_id: int | None = None,
) -> OperatorNotification:
    """Persist an operator notification record in PostgreSQL."""
    notif = OperatorNotification(
        business_id=business_id,
        conversation_id=conversation_id,
        booking_id=booking_id,
        event_type=event_type,
        payload_json=payload,
        is_read=False,
    )
    db.add(notif)
    db.flush()
    return notif


async def notify_operator(
    db: Session,
    business_id: int,
    event_type: str,
    payload: dict[str, Any],
    conversation_id: int | None = None,
    booking_id: int | None = None,
) -> OperatorNotification:
    """Persist a notification in PostgreSQL and broadcast it to connected WebSocket clients."""
    notif = record_operator_notification(
        db=db,
        business_id=business_id,
        event_type=event_type,
        payload=payload,
        conversation_id=conversation_id,
        booking_id=booking_id,
    )
    db.commit()
    db.refresh(notif)

    event_message = {
        "id": notif.id,
        "business_id": business_id,
        "conversation_id": conversation_id,
        "booking_id": booking_id,
        "event_type": event_type,
        "payload": payload,
        "created_at": notif.created_at.astimezone(timezone.utc).isoformat()
        if notif.created_at
        else datetime.now(timezone.utc).isoformat(),
    }
    await connection_manager.broadcast_to_business(business_id, event_message)
    return notif