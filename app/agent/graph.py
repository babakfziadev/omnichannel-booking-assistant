import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agent.prompts import INTENT_AND_SLOT_SYSTEM_PROMPT, RESPONSE_SYNTHESIS_SYSTEM_PROMPT
from app.agent.state import AgentState, IntentType
from app.agent.tools import (
    cancel_booking_tool,
    check_slots_tool,
    create_booking_tool,
    list_services_and_staff,
)
from app.config import get_settings

settings = get_settings()


def _build_chat_model() -> ChatOpenAI | None:
    if not settings.llm_api_key:
        return None
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "api_key": settings.llm_api_key,
        "temperature": 0.1,
    }
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    return ChatOpenAI(**kwargs)


def _resolve_service_name(raw_text: str, locale: str | None = None) -> str | None:
    target_locale = locale or settings.default_locale
    lowered = raw_text.lower()
    for service_key, keywords in settings.service_keyword_map.items():
        if any(kw.lower() in lowered for kw in keywords):
            labels = settings.service_labels.get(service_key, {})
            return labels.get(target_locale) or labels.get("en") or service_key
    return None


def _fallback_extract(state: AgentState) -> dict[str, Any]:
    raw_text = state.get("user_message") or ""
    text = raw_text.lower()
    existing_ctx = state.get("context") or {}
    locale = state.get("locale") or existing_ctx.get("locale") or settings.default_locale

    date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", raw_text)
    time_match = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", raw_text)
    booking_id_match = re.search(r"(?:booking\s*#?|#)\s*(\d+)", text)

    target_date = date_match.group(1) if date_match else None
    preferred_time = (
        f"{int(time_match.group(1)):02d}:{time_match.group(2)}"
        if time_match
        else None
    )
    booking_id = int(booking_id_match.group(1)) if booking_id_match else None
    service_name = _resolve_service_name(raw_text=raw_text, locale=locale)

    slots = {
        "service_name": service_name,
        "staff_name": None,
        "target_date": target_date,
        "preferred_time": preferred_time,
        "booking_id": booking_id,
    }
    merged_context = {**existing_ctx, **{k: v for k, v in slots.items() if v is not None}}

    handoff_keywords = ("human", "operator", "agent", "manager", "secretary", "complaint")
    if any(word in text for word in handoff_keywords):
        return {
            "intent": "human_handoff",
            "extracted_slots": slots,
            "context": merged_context,
            "requires_handoff": True,
            "handoff_reason": "User requested human assistance.",
        }

    if "cancel" in text or "لغو" in raw_text:
        return {
            "intent": "cancel_booking",
            "extracted_slots": slots,
            "context": merged_context,
            "requires_handoff": False,
            "handoff_reason": None,
        }

    if any(k in text for k in ("book", "appointment", "reserve")) or any(k in raw_text for k in ("رزرو", "نوبت")):
        return {
            "intent": "book_appointment",
            "extracted_slots": slots,
            "context": merged_context,
            "requires_handoff": False,
            "handoff_reason": None,
        }

    if any(k in text for k in ("slot", "available", "schedule", "time")) or any(k in raw_text for k in ("ساعت", "زمان", "خالی", "وقت")):
        return {
            "intent": "check_slots",
            "extracted_slots": slots,
            "context": merged_context,
            "requires_handoff": False,
            "handoff_reason": None,
        }

    return {
        "intent": "general_inquiry",
        "extracted_slots": slots,
        "context": merged_context,
        "requires_handoff": False,
        "handoff_reason": None,
    }


def _fallback_synthesize(state: AgentState) -> str:
    booking_result = state.get("booking_result") or {}
    if booking_result.get("ok"):
        b = booking_result
        if b.get("status") == "cancelled":
            return f"Booking #{b.get('booking_id')} has been cancelled."
        if "start_at" in b and "end_at" in b:
            return f"Booking confirmed (#{b['booking_id']}) from {b['start_at']} to {b['end_at']}."
        return f"Booking #{b.get('booking_id')} updated successfully."
    if booking_result.get("error"):
        available = state.get("available_slots") or []
        if available:
            sample_times = ", ".join(s.get("start_local", "") for s in available[:5])
            return f"{booking_result['error']} Available times: {sample_times}."
        return booking_result["error"]
    if state.get("available_slots"):
        count = len(state["available_slots"])
        return f"Found {count} available slot(s) for the requested date."
    return "How can I help you with your appointment or inquiry today?"


def build_agent_graph(db: Session):
    llm = _build_chat_model()

    def analyze_node(state: AgentState) -> dict[str, Any]:
        if llm is None:
            return _fallback_extract(state)

        catalog = list_services_and_staff(db, state["business_id"])
        payload = {
            "user_message": state.get("user_message", ""),
            "history": (state.get("history") or [])[-8:],
            "context": state.get("context") or {},
            "available_catalog": catalog,
        }
        try:
            response = llm.invoke(
                [
                    SystemMessage(content=INTENT_AND_SLOT_SYSTEM_PROMPT),
                    HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
                ]
            )
        except Exception:
            return _fallback_extract(state)

        raw = response.content if isinstance(response.content, str) else str(response.content)
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            return _fallback_extract(state)

        intent: IntentType = parsed.get("intent") or "general_inquiry"
        slots = {
            "service_name": parsed.get("service_name"),
            "staff_name": parsed.get("staff_name"),
            "target_date": parsed.get("target_date"),
            "preferred_time": parsed.get("preferred_time"),
            "booking_id": parsed.get("booking_id"),
        }
        merged_context = {**(state.get("context") or {}), **{k: v for k, v in slots.items() if v is not None}}

        return {
            "intent": intent,
            "extracted_slots": slots,
            "context": merged_context,
            "requires_handoff": bool(parsed.get("requires_handoff", intent == "human_handoff")),
            "handoff_reason": parsed.get("handoff_reason"),
        }

    def route_after_analysis(state: AgentState) -> str:
        if state.get("requires_handoff") or state.get("intent") == "human_handoff":
            return "handoff"
        intent = state.get("intent")
        if intent in ("check_slots", "book_appointment"):
            return "slots_and_booking"
        if intent == "cancel_booking":
            return "cancel"
        return "synthesize"

    def slots_and_booking_node(state: AgentState) -> dict[str, Any]:
        slots = {**(state.get("context") or {}), **(state.get("extracted_slots") or {})}
        target_date = slots.get("target_date")
        service_name = slots.get("service_name")
        staff_name = slots.get("staff_name")
        preferred_time = slots.get("preferred_time")

        if not target_date:
            return {"available_slots": [], "booking_result": None}

        slot_res = check_slots_tool(
            db=db,
            business_id=state["business_id"],
            target_date_str=target_date,
            service_name=service_name,
            staff_name=staff_name,
        )
        available = slot_res.get("slots", []) if slot_res.get("ok") else []

        booking_result: dict[str, Any] | None = None
        if state.get("intent") == "book_appointment" and available and preferred_time:
            matched = next(
                (s for s in available if preferred_time in s.get("start_local", "")),
                None,
            )
            if matched:
                booking_result = create_booking_tool(
                    db=db,
                    business_id=state["business_id"],
                    customer_id=state["customer_id"],
                    start_at_utc_str=matched["start_at_utc"],
                    service_id=matched["service_id"],
                    staff_id=matched["staff_id"],
                    conversation_id=state.get("conversation_id"),
                )
            else:
                booking_result = {
                    "ok": False,
                    "error": f"Requested time {preferred_time} is not available on {target_date}.",
                }
        elif state.get("intent") == "book_appointment" and not available:
            booking_result = {
                "ok": False,
                "error": f"No available slots found on {target_date}.",
            }

        return {
            "available_slots": available,
            "booking_result": booking_result,
        }

    def cancel_node(state: AgentState) -> dict[str, Any]:
        slots = {**(state.get("context") or {}), **(state.get("extracted_slots") or {})}
        booking_id = slots.get("booking_id")
        if not booking_id:
            return {"booking_result": {"ok": False, "error": "Missing booking_id."}}
        res = cancel_booking_tool(
            db=db,
            business_id=state["business_id"],
            booking_id=int(booking_id),
        )
        return {"booking_result": res}

    def handoff_node(state: AgentState) -> dict[str, Any]:
        return {
            "requires_handoff": True,
            "handoff_reason": state.get("handoff_reason") or "Escalated to operator.",
            "reply_text": "I have transferred your conversation to a team member who will assist you shortly.",
        }

    def synthesize_node(state: AgentState) -> dict[str, Any]:
        if state.get("reply_text"):
            return {"reply_text": state["reply_text"]}

        if llm is None:
            return {"reply_text": _fallback_synthesize(state)}

        catalog = list_services_and_staff(db, state["business_id"])
        summary_input = {
            "user_message": state.get("user_message", ""),
            "intent": state.get("intent"),
            "extracted_slots": state.get("extracted_slots", {}),
            "available_slots": (state.get("available_slots") or [])[:10],
            "booking_result": state.get("booking_result"),
            "catalog": catalog,
        }
        try:
            res = llm.invoke(
                [
                    SystemMessage(content=RESPONSE_SYNTHESIS_SYSTEM_PROMPT),
                    HumanMessage(content=json.dumps(summary_input, ensure_ascii=False)),
                ]
            )
            reply = res.content if isinstance(res.content, str) else str(res.content)
            return {"reply_text": reply.strip()}
        except Exception:
            return {"reply_text": _fallback_synthesize(state)}

    builder = StateGraph(AgentState)
    builder.add_node("analyze", analyze_node)
    builder.add_node("slots_and_booking", slots_and_booking_node)
    builder.add_node("cancel", cancel_node)
    builder.add_node("handoff", handoff_node)
    builder.add_node("synthesize", synthesize_node)

    builder.add_edge(START, "analyze")
    builder.add_conditional_edges(
        "analyze",
        route_after_analysis,
        {
            "slots_and_booking": "slots_and_booking",
            "cancel": "cancel",
            "handoff": "handoff",
            "synthesize": "synthesize",
        },
    )
    builder.add_edge("slots_and_booking", "synthesize")
    builder.add_edge("cancel", "synthesize")
    builder.add_edge("handoff", END)
    builder.add_edge("synthesize", END)

    return builder.compile()
