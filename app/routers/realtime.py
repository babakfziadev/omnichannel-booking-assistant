from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import RealtimeFeedResponse
from app.services.event_pipeline import EventPipeline

router = APIRouter(prefix="/api/v1/realtime", tags=["Realtime & Live Feed"])


@router.get("/feed", response_model=RealtimeFeedResponse)
def get_live_feed(
    business_id: int = Query(default=1, ge=1),
    unread_only: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> RealtimeFeedResponse:
    pipeline = EventPipeline(db)
    snapshot = pipeline.get_live_snapshot(
        business_id=business_id,
        unread_only=unread_only,
    )
    return RealtimeFeedResponse(**snapshot)