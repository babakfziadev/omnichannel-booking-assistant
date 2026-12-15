import json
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


def _fallback_extract(state: AgentState) -> dict[str, Any]:
    text = (state.get("user_message") or "").lower()
    handoff_keywords = ("human", "operator", "agent", "manager", "secretary", "complaint")
    if any(word in text for word in handoff_keywords):
        return {
            "intent": "human_handoff",
            "extracted_slots": {},
            "requires_handoff": True,
            "handoff_reason": "User requested human assistance.",
        }

    if "cancel" in text:
        return {
            "intent": "cancel_booking",
            "extracted_slots": {},
            "requires_handoff": False,
            "handoff_reason": None,
        }

    if "book" in text or "appointment" in text or "reserve" in text:
        return {
            "intent": "book_appointment",
            "extracted_slots": {},
            "requires_handoff": False,
            "handoff_reason": None,
        }

    if "slot" in text or "available" in text or "schedule" in text or "time" in text:
        return {
            "intent": "check_slots",
            "extracted_slots": {},
            "requires_handoff": False,
            "handoff_reason": None,
        }

    return {
        "intent": "general_inquiry",
        "extracted_slots": {},
        "requires_handoff": False,
        "handoff_reason": None,
    }


def build_agent_graph(db: Session):
    llm = _build_chat_model()

    def analyze_node(state: AgentState) -> dict[str, Any]:
        if llm is None:
            return _fallback_extract(state)

        catalog = list_services_and_staff(db, state["business_id"])
        payload = {
            "user_message": state.get("user_message", ""),
            "history": state.get("history", [])[-8:],
            "context": state.get("context", {}),
            "available_catalog": catalog,
        }
        response = llm.invoke(
            [
                SystemMessage(content=INTENT_AND_SLOT_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ]
        )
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
        merged_context = {**state.get("context", {}), **{k: v for k, v in slots.items() if v is not None}}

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
        slots = {**state.get("context", {}), **state.get("extracted_slots", {})}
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

        return {
            "available_slots": available,
            "booking_result": booking_result,
        }

    def cancel_node(state: AgentState) -> dict[str, Any]:
        slots = {**state.get("context", {}), **state.get("extracted_slots", {})}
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
            booking_result = state.get("booking_result") or {}
            if booking_result.get("ok"):            
                b = state["booking_result"]
                return {"reply_text": f"Booking confirmed (#{b['booking_id']}) from {b['start_at']} to {b['end_at']}."}
            if state.get("available_slots"):
                count = len(state["available_slots"])
                return {"reply_text": f"Found {count} available slot(s) for the requested date."}
            return {"reply_text": "How can I help you with your appointment or inquiry today?"}

        catalog = list_services_and_staff(db, state["business_id"])
        summary_input = {
            "user_message": state.get("user_message", ""),
            "intent": state.get("intent"),
            "extracted_slots": state.get("extracted_slots", {}),
            "available_slots": state.get("available_slots", [])[:10],
            "booking_result": state.get("booking_result"),
            "catalog": catalog,
        }
        res = llm.invoke(
            [
                SystemMessage(content=RESPONSE_SYNTHESIS_SYSTEM_PROMPT),
                HumanMessage(content=json.dumps(summary_input, ensure_ascii=False)),
            ]
        )
        reply = res.content if isinstance(res.content, str) else str(res.content)
        return {"reply_text": reply.strip()}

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