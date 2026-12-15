from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Booking

router = APIRouter(prefix="/api/v1/bookings", tags=["Bookings"])


class BookingStatusUpdate(BaseModel):
    status: str = Field(pattern="^(pending|confirmed|cancelled|completed)$")


@router.get("")
def list_bookings(
    business_id: int = Query(default=1, ge=1),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(Booking).filter(Booking.business_id == business_id)
    if status:
        query = query.filter(Booking.status == status)

    bookings = query.order_by(Booking.start_at.desc()).all()
    return [
        {
            "id": b.id,
            "business_id": b.business_id,
            "customer_id": b.customer_id,
            "staff_id": b.staff_id,
            "service_id": b.service_id,
            "conversation_id": b.conversation_id,
            "start_at": b.start_at,
            "end_at": b.end_at,
            "status": b.status,
            "notes": b.notes,
        }
        for b in bookings
    ]


@router.patch("/{booking_id}/status")
def update_booking_status(
    booking_id: int,
    payload: BookingStatusUpdate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")

    booking.status = payload.status
    db.commit()
    return {"id": booking.id, "status": booking.status}