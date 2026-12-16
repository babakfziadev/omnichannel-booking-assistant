# Omnichannel AI Booking & Customer Operations Agent

A multi-tenant, omnichannel conversational booking and customer operations backend built with **FastAPI**, **LangGraph**, **PostgreSQL**, and **SQLAlchemy**, complete with a lightweight web-based simulation dashboard for real-time end-to-end testing.

## Overview

Modern service businesses (clinics, salons, consulting centers) receive appointment requests across multiple channels such as Webchat, WhatsApp, and Instagram. This project provides a unified backend and AI agent workflow that:

* **Understands user intent & extracts booking entities** (`service_name`, `staff_name`, `target_date`, `preferred_time`, `booking_id`).
* **Queries real-time availability** and prevents double-booking conflicts.
* **Executes appointment bookings and cancellations** directly against PostgreSQL.
* **Supports seamless human handoff** when users ask for an operator or raise complex issues, complete with operator reply and notification workflows.
* **Ensures idempotent webhook ingestion** by deduplicating inbound provider events (`ProcessedWebhookEvent`).
* **Provides graceful fallback execution** so the entire booking lifecycle remains functional even without an active LLM API key.
* **Emits real-time operational events** (`booking_created`, `booking_cancelled`, etc.) visible in an integrated web demo console.

## System Architecture

The platform follows a layered, event-aware architecture separating channel ingestion, conversational orchestration (LangGraph), domain tools, and persistent storage.

### High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Clients["Channels & Simulation UI"]
        UI["Web Demo Dashboard (/)<br/>index.html"]
        WH["Omnichannel Webhooks<br/>(Webchat / WhatsApp / Instagram)"]
        REST["REST API Clients<br/>(Bookings, Conversations & Feed)"]
    end

    subgraph API["FastAPI Application Layer"]
        Static["Static File Mount (/static)"]
        WebhooksRouter["Webhooks Router (/api/v1/webhooks)"]
        BookingsRouter["Bookings Router (/api/v1/bookings)"]
        ConvRouter["Conversations Router (/api/v1/conversations)"]
        RealtimeRouter["Realtime Router (/api/v1/realtime)"]
    end

    subgraph Agent["LangGraph Orchestration Engine (app/agent)"]
        Analyze["analyze_node<br/>(LLM Extraction / Regex Fallback)"]
        Router{"route_after_analysis"}
        Slots["slots_and_booking_node<br/>(Availability + Create Booking)"]
        Cancel["cancel_node<br/>(Cancel Booking)"]
        Handoff["handoff_node<br/>(Escalate to Human)"]
        Synthesize["synthesize_node<br/>(LLM Response / Template Fallback)"]
    end

    subgraph Data["Data & Infrastructure"]
        Tools["Domain Tools (app/agent/tools.py)"]
        DB[("PostgreSQL (Docker)<br/>Businesses, Customers, Conversations,<br/>Bookings, Notifications, Events")]
    end

    UI --> Static
    UI --> WebhooksRouter
    UI --> BookingsRouter
    UI --> ConvRouter
    UI --> RealtimeRouter
    WH --> WebhooksRouter
    REST --> BookingsRouter
    REST --> ConvRouter
    REST --> RealtimeRouter

    WebhooksRouter --> Analyze
    Analyze --> Router
    Router -->|"check_slots / book_appointment"| Slots
    Router -->|"cancel_booking"| Cancel
    Router -->|"human_handoff"| Handoff
    Router -->|"general_inquiry"| Synthesize

    Slots --> Synthesize
    Cancel --> Synthesize

    Slots --> Tools
    Cancel --> Tools
    Analyze --> Tools
    Synthesize --> Tools

    Tools --> DB
    BookingsRouter --> DB
    ConvRouter --> DB
    RealtimeRouter --> DB
```

### LangGraph Execution Flow

```mermaid
stateDiagram-v2
    [*] --> analyze
    analyze --> slots_and_booking : intent in [check_slots, book_appointment]
    analyze --> cancel : intent == cancel_booking
    analyze --> handoff : requires_handoff or intent == human_handoff
    analyze --> synthesize : intent == general_inquiry

    slots_and_booking --> synthesize
    cancel --> synthesize
    handoff --> [*]
    synthesize --> [*]
```

## Prerequisites

* **Docker Desktop** (or Docker Engine + Docker Compose) running locally
* **Python 3.11+**
* *(Optional)* An OpenAI-compatible API key (`LLM_API_KEY`) to enable full LLM-driven intent analysis and natural response synthesis. If omitted, the agent automatically uses its built-in rule-based fallback engine.

## Getting Started (Local Setup & Run)

### 1. Start Infrastructure Containers (PostgreSQL)

Ensure Docker Desktop is open and running, then start the database container(s):

```bash
docker compose up -d
```

Verify that the containers are healthy and running:

```bash
docker compose ps
```

### 2. Create & Activate Virtual Environment

```bash
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root (or set environment variables) matching `app/config.py`:

```env
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/booking_db
LLM_API_KEY=
LLM_MODEL=gpt-4o-mini
LLM_BASE_URL=
```

> **Note:** Leaving `LLM_API_KEY` empty activates the deterministic fallback mode (`_fallback_extract` and `_fallback_synthesize`), allowing immediate local testing without external API costs.

### 5. Run the FastAPI Server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Using the Web Demo Dashboard

Once both Docker and `uvicorn` are running, open your browser at:

```text
http://localhost:8000/
```

From the integrated dashboard, you can test the full lifecycle:

1. **Simulate Omnichannel Messages:** Send messages via Webchat or channel webhook payloads (`webchat`, `whatsapp`, `instagram`).
2. **Inspect Agent Reasoning:** View the detected `intent`, `conversation_status`, and agent reply in real time.
3. **Manage Bookings:** View active appointments (`GET /api/v1/bookings`) and update/cancel statuses (`PATCH /api/v1/bookings/{booking_id}/status`).
4. **Handle Human Handoffs & Notifications:** Monitor escalated conversations, send operator replies, and mark notifications as read.
5. **Monitor Realtime Feed:** Watch live domain events (`GET /api/v1/realtime/feed`) update automatically as bookings are created or cancelled.

## Core API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the interactive Web Demo Dashboard (`app/static/index.html`) |
| `GET` | `/health` | Health check endpoint returning service status |
| `POST` | `/api/v1/webhooks/webchat` | Receives Web Chat messages, deduplicates events, and runs the LangGraph agent |
| `GET` | `/api/v1/webhooks/{channel}` | Verifies webhook subscriptions for `whatsapp` and `instagram` (`hub.challenge`) |
| `POST` | `/api/v1/webhooks/{channel}` | Handles incoming payloads for `whatsapp`, `instagram`, and `webchat` |
| `GET` | `/api/v1/bookings` | Lists bookings for a business with optional `status` filter |
| `PATCH` | `/api/v1/bookings/{booking_id}/status` | Updates booking status (emits cancellation event when set to `cancelled`) |
| `GET` | `/api/v1/conversations` | Lists conversations with customer info and current status (`ai_active` / handoff) |
| `GET` | `/api/v1/conversations/{conversation_id}/messages` | Returns chronological message history for a conversation |
| `POST` | `/api/v1/conversations/{conversation_id}/reply` | Sends an operator reply and optionally resolves handoff back to `ai_active` |
| `PATCH` | `/api/v1/conversations/{conversation_id}/status` | Updates conversation status or assigned staff |
| `GET` | `/api/v1/conversations/notifications/list` | Lists operator notifications (`unread_only` supported) |
| `POST` | `/api/v1/conversations/notifications/{notification_id}/read` | Marks an operator notification as read |
| `GET` | `/api/v1/realtime/feed` | Retrieves live/real-time snapshot events for a business |

## Future Roadmap

* **Multi-Department Routing:** Expand the LangGraph router to handle specialized sub-domains (doctor directories, clinic locations/hours, service catalogs, and RAG-backed medical FAQs).
* **Sub-Channel / Thread Mapping:** Map platform-specific identifiers (`message_thread_id` in Telegram, `channel_id` in Discord/Slack) directly to dedicated department sub-graphs.
* **Production Outbound Dispatchers:** Connect live outbound delivery adapters for Meta WhatsApp Cloud API, Instagram Messaging API, and Telegram Bot API.