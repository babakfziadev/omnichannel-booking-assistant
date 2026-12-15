from datetime import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    Business,
    Service,
    StaffMember,
    StaffService,
    WorkingSchedule,
)


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    try:
        business = Business(
            name="Iran Skin Clinic",
            slug="iran-skin-clinic",
            timezone="Asia/Tehran",
            is_active=True,
        )
        db.add(business)
        db.flush()

        staff = StaffMember(
            business_id=business.id,
            full_name="Dr. Tehranian",
            role="provider",
            is_active=True,
        )
        service = Service(
            business_id=business.id,
            name="Consultation",
            duration_minutes=30,
            price=Decimal("500000"),
            is_active=True,
        )
        fa_service = Service(
            business_id=business.id,
            name="مشاوره تخصصی پوست",
            duration_minutes=30,
            price=Decimal("500000"),
            is_active=True,
        )
        db.add_all([staff, service, fa_service])
        db.flush()

        db.add_all(
            [
                StaffService(
                    business_id=business.id,
                    staff_id=staff.id,
                    service_id=service.id,
                ),
                StaffService(
                    business_id=business.id,
                    staff_id=staff.id,
                    service_id=fa_service.id,
                ),
            ]
        )

        # Wednesday (2026-12-16 -> weekday 2)
        db.add(
            WorkingSchedule(
                business_id=business.id,
                staff_id=staff.id,
                day_of_week=2,
                start_time=time(10, 0),
                end_time=time(13, 0),
                slot_interval_minutes=30,
                is_active=True,
            )
        )
        db.commit()
    finally:
        db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_instagram_webhook_parses_sender_id(client: TestClient):
    res = client.post(
        "/api/v1/webhooks/instagram",
        json={
            "business_slug": "iran-skin-clinic",
            "sender_id": "ig-test-101",
            "customer_name": "Sara",
            "message": "Salam, what are the available slots for Consultation on 2026-12-16?",
            "provider_message_id": "msg-ig-test-1",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["channel"] == "instagram"
    assert data["recipient_id"] == "ig-test-101"


def test_booking_creation_and_conflict_prevention(client: TestClient):
    first = client.post(
        "/api/v1/webhooks/webchat",
        json={
            "business_slug": "iran-skin-clinic",
            "user_id": "web-test-20",
            "customer_name": "Nima",
            "message": "Please book Consultation on 2026-12-16 at 11:00.",
            "provider_message_id": "msg-book-test-20",
        },
    )
    assert first.status_code == 200
    first_data = first.json()
    assert first_data["status"] == "ok"

    if first_data.get("metadata", {}).get("status") == "waiting_slot_confirmation":
        confirm = client.post(
            "/api/v1/webhooks/webchat",
            json={
                "business_slug": "iran-skin-clinic",
                "user_id": "web-test-20",
                "customer_name": "Nima",
                "message": "Yes, please confirm Consultation on 2026-12-16 at 11:00.",
                "provider_message_id": "msg-book-test-20-confirm",
            },
        )
        assert confirm.status_code == 200

    bookings_res = client.get("/api/v1/bookings", params={"business_id": 1})
    assert bookings_res.status_code == 200
    bookings = bookings_res.json()
    assert len(bookings) == 1
    assert bookings[0]["status"] == "confirmed"

    conflict = client.post(
        "/api/v1/webhooks/webchat",
        json={
            "business_slug": "iran-skin-clinic",
            "user_id": "web-test-21",
            "customer_name": "Reza",
            "message": "I want to book Consultation on 2026-12-16 at 11:00 too.",
            "provider_message_id": "msg-book-test-21",
        },
    )
    assert conflict.status_code == 200

    bookings_after_conflict = client.get("/api/v1/bookings", params={"business_id": 1}).json()
    assert len(bookings_after_conflict) == 1

    feed_res = client.get("/api/v1/realtime/feed", params={"business_id": 1})
    assert feed_res.status_code == 200
    feed = feed_res.json()
    assert feed["unread_notifications_count"] >= 1
    assert any(n["event_type"] == "booking_created" for n in feed["notifications"])


def test_booking_cancellation_and_slot_release(client: TestClient):
    created = client.post(
        "/api/v1/webhooks/webchat",
        json={
            "business_slug": "iran-skin-clinic",
            "user_id": "web-test-30",
            "customer_name": "Sara",
            "message": "Please book Consultation on 2026-12-16 at 10:00.",
            "provider_message_id": "msg-book-test-30",
        },
    )
    assert created.status_code == 200
    if created.json().get("metadata", {}).get("status") == "waiting_slot_confirmation":
        confirm = client.post(
            "/api/v1/webhooks/webchat",
            json={
                "business_slug": "iran-skin-clinic",
                "user_id": "web-test-30",
                "customer_name": "Sara",
                "message": "Yes, please confirm Consultation on 2026-12-16 at 10:00.",
                "provider_message_id": "msg-book-test-30-confirm",
            },
        )
        assert confirm.status_code == 200

    bookings = client.get("/api/v1/bookings", params={"business_id": 1}).json()
    assert len(bookings) == 1
    booking_id = bookings[0]["id"]

    cancel_res = client.post(
        "/api/v1/webhooks/webchat",
        json={
            "business_slug": "iran-skin-clinic",
            "user_id": "web-test-30",
            "customer_name": "Sara",
            "message": f"Please cancel booking #{booking_id}.",
            "provider_message_id": "msg-cancel-test-30",
        },
    )
    assert cancel_res.status_code == 200

    cancelled_bookings = client.get(
        "/api/v1/bookings",
        params={"business_id": 1, "status": "cancelled"},
    ).json()
    assert any(b["id"] == booking_id and b["status"] == "cancelled" for b in cancelled_bookings)

    feed = client.get("/api/v1/realtime/feed", params={"business_id": 1}).json()
    assert any(n["event_type"] == "booking_cancelled" for n in feed["notifications"])