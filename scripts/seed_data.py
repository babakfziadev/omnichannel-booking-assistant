from datetime import time
import sys
from pathlib import Path
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

# Ensure the project root is on sys.path when running the script directly.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.database import Base, SessionLocal, engine
from app.models import (
    Business,
    Service,
    StaffMember,
    StaffService,
    WorkingSchedule,
)


def get_or_create_business(db: Session, slug: str, name: str, timezone: str = "Asia/Tehran") -> Business:
    business = db.scalar(select(Business).where(Business.slug == slug))
    if business:
        return business
    business = Business(name=name, slug=slug, timezone=timezone, is_active=True)
    db.add(business)
    db.flush()
    return business


def get_or_create_staff(
    db: Session,
    business_id: int,
    full_name: str,
    role: str = "provider",
) -> StaffMember:
    staff = db.scalar(
        select(StaffMember).where(
            StaffMember.business_id == business_id,
            StaffMember.full_name == full_name,
        )
    )
    if staff:
        return staff
    staff = StaffMember(
        business_id=business_id,
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db.add(staff)
    db.flush()
    return staff


def get_or_create_service(
    db: Session,
    business_id: int,
    name: str,
    duration_minutes: int,
    price: Decimal,
) -> Service:
    service = db.scalar(
        select(Service).where(
            Service.business_id == business_id,
            Service.name == name,
        )
    )
    if service:
        return service
    service = Service(
        business_id=business_id,
        name=name,
        duration_minutes=duration_minutes,
        price=price,
        is_active=True,
    )
    db.add(service)
    db.flush()
    return service


def ensure_staff_service(db: Session, business_id: int, staff_id: int, service_id: int) -> None:
    existing = db.scalar(
        select(StaffService).where(
            StaffService.business_id == business_id,
            StaffService.staff_id == staff_id,
            StaffService.service_id == service_id,
        )
    )
    if not existing:
        db.add(
            StaffService(
                business_id=business_id,
                staff_id=staff_id,
                service_id=service_id,
            )
        )


def ensure_schedule(
    db: Session,
    business_id: int,
    staff_id: int,
    day_of_week: int,
    start_time: time,
    end_time: time,
    slot_interval_minutes: int = 30,
) -> None:
    existing = db.scalar(
        select(WorkingSchedule).where(
            WorkingSchedule.business_id == business_id,
            WorkingSchedule.staff_id == staff_id,
            WorkingSchedule.day_of_week == day_of_week,
            WorkingSchedule.start_time == start_time,
        )
    )
    if not existing:
        db.add(
            WorkingSchedule(
                business_id=business_id,
                staff_id=staff_id,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                slot_interval_minutes=slot_interval_minutes,
                is_active=True,
            )
        )


def run_seed() -> None:
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        business = get_or_create_business(
            db=db,
            slug="iran-skin-clinic",
            name="کلینیک تخصصی پوست و زیبایی پارس",
            timezone="Asia/Tehran",
        )

        # Two service providers with distinct schedules.
        dr_rad = get_or_create_staff(db, business.id, "دکتر سارا راد", role="provider")
        dr_karimi = get_or_create_staff(db, business.id, "دکتر علی کریمی", role="provider")

        # Sample services.
        consult = get_or_create_service(db, business.id, "مشاوره تخصصی پوست", 30, Decimal("500000"))
        facial = get_or_create_service(db, business.id, "فیشال و پاکسازی عمقی", 60, Decimal("1500000"))
        laser = get_or_create_service(db, business.id, "لیزر درمانی", 45, Decimal("1200000"))

        # Assign services to staff members.
        ensure_staff_service(db, business.id, dr_rad.id, consult.id)
        ensure_staff_service(db, business.id, dr_rad.id, facial.id)

        ensure_staff_service(db, business.id, dr_karimi.id, consult.id)
        ensure_staff_service(db, business.id, dr_karimi.id, laser.id)

        # Weekly schedule (0=Monday .. 6=Sunday in Python weekday()).
        # Dr. Rad: Mon, Wed, Thu (0, 2, 3) from 10:00 to 16:00.
        for day in (0, 2, 3):
            ensure_schedule(db, business.id, dr_rad.id, day, time(10, 0), time(16, 0), 30)

        # Dr. Karimi: Tue, Wed, Sat (1, 2, 5) from 12:00 to 19:00.
        for day in (1, 2, 5):
            ensure_schedule(db, business.id, dr_karimi.id, day, time(12, 0), time(19, 0), 30)

        db.commit()
        print(f"Seed completed successfully for business: {business.name} (id={business.id})")


if __name__ == "__main__":
    run_seed()