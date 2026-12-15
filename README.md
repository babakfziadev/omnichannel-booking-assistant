# Omnichannel Customer & Booking Automation Assistant

An omnichannel customer communication, appointment booking, operator handoff, and live event feed system built with **FastAPI**, **SQLAlchemy**, and **LangGraph**, configured for multi-channel messaging (`webchat`, `whatsapp`, and `instagram`) and clinic scheduling workflows such as `iran-skin-clinic`.

## Key Capabilities

* **Multi-Channel Webhook Ingestion & Idempotency:** Handles incoming payloads across `webchat`, `whatsapp`, and `instagram` (supporting simplified payloads with `sender_id` as well as Meta webhook structures), deduplicating repeated events via `ProcessedWebhookEvent`[cite: 1, 2, 7].
* **Agentic Booking & Fallback Resilience:** Orchestrates slot discovery, appointment creation, cancellation, and operator escalation through a LangGraph workflow backed by booking services and fallback handling when external LLM calls fail[cite: 3, 4].
* **Conflict-Aware Scheduling & Persistence:** Persists `Business`, `StaffMember`, `Service`, `StaffService`, `WorkingSchedule`, `Customer`, `Conversation`, `Message`, and `Booking` records with overlap checks and conversation state tracking (`ai_active`, `waiting_slot_confirmation`, `human_handoff`, `closed`)[cite: 5, 6, 7, 9].
* **Operator Handoff & Realtime Feed:** Records `OperatorNotification` events (`booking_created`, `booking_cancelled`, `new_handoff`) and exposes live feed snapshots and operator reply endpoints[cite: 3, 9, 10].

## Project Structure

```text
app/
  agent/           # LangGraph workflow and booking/slot tools
  channels/        # Channel adapters (webchat, whatsapp, instagram)
  models/          # SQLAlchemy models (business, conversation, booking)
  routers/         # FastAPI routers (webhooks, bookings, conversations, realtime)
  services/        # ChatService, booking logic, and EventPipeline
  schemas.py       # Shared Pydantic schemas
scripts/
  simulate_webhook.py
tests/
  test_booking_flow.py