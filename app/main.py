from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.bookings import router as bookings_router
from app.routers.conversations import router as conversations_router
from app.routers.realtime import router as realtime_router
from app.routers.webhooks import router as webhooks_router

app = FastAPI(
    title="Omnichannel Booking Assistant API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(webhooks_router)
app.include_router(conversations_router)
app.include_router(bookings_router)
app.include_router(realtime_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}