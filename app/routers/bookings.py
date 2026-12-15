from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Booking
from app.schemas import BookingResponse, BookingStatus
from app.services.event_pipeline import EventPipeline

router = APIRouter(prefix="/api/v1/bookings", tags=["Bookings"])


class BookingStatusUpdate(BaseModel):
    status: BookingStatus = Field(...)


@router.get("", response_model=list[BookingResponse])
def list_bookings(
    business_id: int = Query(default=1, ge=1),
    status: BookingStatus | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[BookingResponse]:
    query = db.query(Booking).filter(Booking.business_id == business_id)
    if status:
        query = query.filter(Booking.status == status)

    bookings = query.order_by(Booking.start_at.desc()).all()
    return [BookingResponse.model_validate(b) for b in bookings]


@router.patch("/{booking_id}/status")
def update_booking_status(
    booking_id: int,
    payload: BookingStatusUpdate,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")

    previous_status = booking.status
    booking.status = payload.status
    if payload.status == "cancelled" and previous_status != "cancelled":
        EventPipeline(db).emit_booking_cancelled(
            business_id=booking.business_id,
            booking_id=booking.id,
            conversation_id=booking.conversation_id,
        )
    db.commit()
    return {"id": booking.id, "status": booking.status}