from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Service, StaffMember, StaffService
from app.services.booking_service import (
    BookingError,
    cancel_booking as svc_cancel_booking,
    create_booking as svc_create_booking,
    get_available_slots as svc_get_available_slots,
)


def list_services_and_staff(db: Session, business_id: int) -> dict[str, Any]:
    services = list(
        db.scalars(
            select(Service).where(
                Service.business_id == business_id,
                Service.is_active.is_(True),
            )
        ).all()
    )
    staff_members = list(
        db.scalars(
            select(StaffMember).where(
                StaffMember.business_id == business_id,
                StaffMember.is_active.is_(True),
            )
        ).all()
    )
    links = list(
        db.scalars(
            select(StaffService).where(StaffService.business_id == business_id)
        ).all()
    )

    staff_to_services: dict[int, list[int]] = {}
    for link in links:
        staff_to_services.setdefault(link.staff_id, []).append(link.service_id)

    return {
        "services": [
            {
                "id": s.id,
                "name": s.name,
                "duration_minutes": s.duration_minutes,
                "price": str(s.price),
            }
            for s in services
        ],
        "staff": [
            {
                "id": st.id,
                "full_name": st.full_name,
                "role": st.role,
                "service_ids": staff_to_services.get(st.id, []),
            }
            for st in staff_members
        ],
    }


def resolve_service_id(db: Session, business_id: int, service_name: str | None) -> int | None:
    if not service_name:
        return None
    normalized = service_name.strip().lower()
    services = list(
        db.scalars(
            select(Service).where(
                Service.business_id == business_id,
                Service.is_active.is_(True),
            )
        ).all()
    )
    for s in services:
        if normalized in s.name.lower() or s.name.lower() in normalized:
            return s.id
    return None


def resolve_staff_id(db: Session, business_id: int, staff_name: str | None) -> int | None:
    if not staff_name:
        return None
    normalized = staff_name.strip().lower()
    staff_list = list(
        db.scalars(
            select(StaffMember).where(
                StaffMember.business_id == business_id,
                StaffMember.is_active.is_(True),
            )
        ).all()
    )
    for st in staff_list:
        if normalized in st.full_name.lower() or st.full_name.lower() in normalized:
            return st.id
    return None


def check_slots_tool(
    db: Session,
    business_id: int,
    target_date_str: str,
    service_name: str | None = None,
    staff_name: str | None = None,
    service_id: int | None = None,
    staff_id: int | None = None,
) -> dict[str, Any]:
    target_date = date.fromisoformat(target_date_str)
    resolved_service_id = service_id or resolve_service_id(db, business_id, service_name)
    resolved_staff_id = staff_id or resolve_staff_id(db, business_id, staff_name)

    if resolved_service_id is None:
        return {
            "ok": False,
            "error": "Service could not be resolved.",
            "slots": [],
        }

    try:
        slots = svc_get_available_slots(
            db=db,
            business_id=business_id,
            target_date_local=target_date,
            service_id=resolved_service_id,
            staff_id=resolved_staff_id,
        )
    except BookingError as exc:
        return {"ok": False, "error": str(exc), "slots": []}

    serialized = [
        {
            "staff_id": slot.staff_id,
            "staff_name": slot.staff_name,
            "service_id": slot.service_id,
            "service_name": slot.service_name,
            "start_at_utc": slot.start_at_utc.isoformat(),
            "end_at_utc": slot.end_at_utc.isoformat(),
            "start_local": slot.start_local.isoformat(),
            "end_local": slot.end_local.isoformat(),
        }
        for slot in slots
    ]
    return {"ok": True, "slots": serialized}


def create_booking_tool(
    db: Session,
    business_id: int,
    customer_id: int,
    start_at_utc_str: str,
    service_id: int,
    staff_id: int,
    conversation_id: int | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    start_dt = datetime.fromisoformat(start_at_utc_str)
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)

    try:
        booking = svc_create_booking(
            db=db,
            business_id=business_id,
            customer_id=customer_id,
            staff_id=staff_id,
            service_id=service_id,
            start_at_utc=start_dt,
            conversation_id=conversation_id,
            notes=notes,
        )
        db.commit()
        db.refresh(booking)
    except BookingError as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "booking_id": booking.id,
        "status": booking.status,
        "start_at": booking.start_at.isoformat(),
        "end_at": booking.end_at.isoformat(),
        "staff_id": booking.staff_id,
        "service_id": booking.service_id,
    }


def cancel_booking_tool(
    db: Session,
    business_id: int,
    booking_id: int,
) -> dict[str, Any]:
    try:
        booking = svc_cancel_booking(db=db, business_id=business_id, booking_id=booking_id)
        db.commit()
        db.refresh(booking)
    except BookingError as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "booking_id": booking.id,
        "status": booking.status,
    }