"""Conditional edge functions for the LangGraph agent."""
from app.agent.state import AgentState


def after_normalize_carrier(state: AgentState) -> str:
    if state.get("requires_human_review") and not state.get("carrier_external_id"):
        return "generate_explanation"
    return "check_duplicate"


def after_check_duplicate(state: AgentState) -> str:
    if state.get("decision") == "reject":
        return "persist_decision"
    return "resolve_entities"


def after_select_contract(state: AgentState) -> str:
    decision = state.get("decision")
    if decision == "dispute":
        return "generate_explanation"
    if state.get("requires_human_review"):
        return "run_validation"
    return "run_validation"


def after_make_decision(state: AgentState) -> str:
    if state.get("requires_human_review"):
        return "generate_explanation_then_interrupt"
    return "generate_explanation"


def after_generate_explanation(state: AgentState) -> str:
    if state.get("requires_human_review") and state.get("decision") is None:
        return "human_review_interrupt"
    return "persist_decision"
