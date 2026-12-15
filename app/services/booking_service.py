from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Booking, Business, Service, StaffMember, StaffService, WorkingSchedule


class BookingError(Exception):
    """Domain error raised for invalid or conflicting booking operations."""


@dataclass(slots=True)
class TimeSlot:
    staff_id: int
    staff_name: str
    service_id: int
    service_name: str
    start_at_utc: datetime
    end_at_utc: datetime
    start_local: datetime
    end_local: datetime


def _get_business_or_raise(db: Session, business_id: int) -> Business:
    business = db.scalar(
        select(Business).where(Business.id == business_id, Business.is_active.is_(True))
    )
    if not business:
        raise BookingError(f"Active business with id={business_id} was not found.")
    return business


def _get_service_or_raise(db: Session, business_id: int, service_id: int) -> Service:
    service = db.scalar(
        select(Service).where(
            Service.id == service_id,
            Service.business_id == business_id,
            Service.is_active.is_(True),
        )
    )
    if not service:
        raise BookingError(f"Active service with id={service_id} was not found for business {business_id}.")
    return service


def _staff_can_provide_service(db: Session, business_id: int, staff_id: int, service_id: int) -> bool:
    link = db.scalar(
        select(StaffService).where(
            StaffService.business_id == business_id,
            StaffService.staff_id == staff_id,
            StaffService.service_id == service_id,
        )
    )
    return link is not None


def _has_overlap(
    db: Session,
    business_id: int,
    staff_id: int,
    start_at_utc: datetime,
    end_at_utc: datetime,
) -> bool:
    stmt = select(Booking.id).where(
        Booking.business_id == business_id,
        Booking.staff_id == staff_id,
        Booking.status.in_(("pending", "confirmed")),
        Booking.start_at < end_at_utc,
        Booking.end_at > start_at_utc,
    )
    return db.scalar(stmt) is not None


def get_available_slots(
    db: Session,
    business_id: int,
    target_date_local: date,
    service_id: int,
    staff_id: int | None = None,
) -> list[TimeSlot]:
    """Return available booking slots for a given local date, service, and optional staff member."""
    business = _get_business_or_raise(db, business_id)
    service = _get_service_or_raise(db, business_id, service_id)
    tz = ZoneInfo(business.timezone)

    staff_stmt = (
        select(StaffMember)
        .join(StaffService, StaffService.staff_id == StaffMember.id)
        .where(
            StaffMember.business_id == business_id,
            StaffMember.is_active.is_(True),
            StaffService.service_id == service.id,
        )
    )
    if staff_id is not None:
        staff_stmt = staff_stmt.where(StaffMember.id == staff_id)

    eligible_staff = list(db.scalars(staff_stmt).all())
    if not eligible_staff:
        return []

    day_of_week = target_date_local.weekday()  # 0=Monday .. 6=Sunday
    service_duration = timedelta(minutes=service.duration_minutes)
    available_slots: list[TimeSlot] = []

    for staff in eligible_staff:
        schedules = list(
            db.scalars(
                select(WorkingSchedule).where(
                    WorkingSchedule.business_id == business_id,
                    WorkingSchedule.staff_id == staff.id,
                    WorkingSchedule.day_of_week == day_of_week,
                    WorkingSchedule.is_active.is_(True),
                )
            ).all()
        )
        if not schedules:
            continue

        for sched in schedules:
            step = timedelta(minutes=sched.slot_interval_minutes)
            cursor_local = datetime.combine(target_date_local, sched.start_time, tzinfo=tz)
            window_end_local = datetime.combine(target_date_local, sched.end_time, tzinfo=tz)

            while cursor_local + service_duration <= window_end_local:
                slot_end_local = cursor_local + service_duration
                start_utc = cursor_local.astimezone(timezone.utc)
                end_utc = slot_end_local.astimezone(timezone.utc)

                if not _has_overlap(db, business_id, staff.id, start_utc, end_utc):
                    available_slots.append(
                        TimeSlot(
                            staff_id=staff.id,
                            staff_name=staff.full_name,
                            service_id=service.id,
                            service_name=service.name,
                            start_at_utc=start_utc,
                            end_at_utc=end_utc,
                            start_local=cursor_local,
                            end_local=slot_end_local,
                        )
                    )

                cursor_local += step

    available_slots.sort(key=lambda s: (s.start_at_utc, s.staff_id))
    return available_slots


def create_booking(
    db: Session,
    business_id: int,
    customer_id: int,
    staff_id: int,
    service_id: int,
    start_at_utc: datetime,
    conversation_id: int | None = None,
    notes: str | None = None,
) -> Booking:
    """Create a confirmed booking after verifying service eligibility and schedule overlap."""
    _get_business_or_raise(db, business_id)
    service = _get_service_or_raise(db, business_id, service_id)

    staff = db.scalar(
        select(StaffMember).where(
            StaffMember.id == staff_id,
            StaffMember.business_id == business_id,
            StaffMember.is_active.is_(True),
        )
    )
    if not staff:
        raise BookingError(f"Active staff member with id={staff_id} was not found.")

    if not _staff_can_provide_service(db, business_id, staff.id, service.id):
        raise BookingError(
            f"Staff member '{staff.full_name}' cannot provide service '{service.name}'."
        )

    start_normalized = (
        start_at_utc.replace(tzinfo=timezone.utc)
        if start_at_utc.tzinfo is None
        else start_at_utc.astimezone(timezone.utc)
    )
    end_normalized = start_normalized + timedelta(minutes=service.duration_minutes)

    if _has_overlap(db, business_id, staff.id, start_normalized, end_normalized):
        raise BookingError("Requested time slot overlaps with an existing booking.")

    booking = Booking(
        business_id=business_id,
        customer_id=customer_id,
        staff_id=staff.id,
        service_id=service.id,
        conversation_id=conversation_id,
        start_at=start_normalized,
        end_at=end_normalized,
        status="confirmed",
        notes=notes,
    )
    db.add(booking)
    db.flush()
    return booking


def cancel_booking(db: Session, business_id: int, booking_id: int) -> Booking:
    """Cancel an existing booking and release its slot."""
    booking = db.scalar(
        select(Booking).where(
            Booking.id == booking_id,
            Booking.business_id == business_id,
        )
    )
    if not booking:
        raise BookingError(f"Booking with id={booking_id} was not found.")

    if booking.status == "cancelled":
        return booking

    booking.status = "cancelled"
    db.flush()
    return booking