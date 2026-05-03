"""Assembles the LangGraph StateGraph for freight bill processing."""
from __future__ import annotations

import inspect
from functools import partial

from langgraph.graph import END, START, StateGraph

from app.agent import nodes
from app.agent.state import AgentState


def _wrap(fn, db):
    async def wrapped(state: AgentState) -> dict:
        sig = inspect.signature(fn)
        if "db" in sig.parameters:
            return await fn(state, db)
        return await fn(state)

    wrapped.__name__ = fn.__name__
    return wrapped


def build_graph(db):
    """Build and compile the StateGraph with the given db session."""
    w = partial(_wrap, db=db)

    builder = StateGraph(AgentState)

    builder.add_node("normalize_carrier", w(nodes.normalize_carrier))
    builder.add_node("check_duplicate", w(nodes.check_duplicate))
    builder.add_node("resolve_entities", w(nodes.resolve_entities))
    builder.add_node("select_contract", nodes.select_contract)
    builder.add_node("run_validation", w(nodes.run_validation))
    builder.add_node("compute_confidence", nodes.compute_confidence)
    builder.add_node("make_decision", nodes.make_decision)
    builder.add_node("generate_explanation", w(nodes.generate_explanation))
    builder.add_node("human_review_interrupt", w(nodes.human_review_interrupt))
    builder.add_node("process_human_decision", w(nodes.process_human_decision))
    builder.add_node("persist_decision", w(nodes.persist_decision))

    builder.add_edge(START, "normalize_carrier")

    builder.add_conditional_edges(
        "normalize_carrier",
        lambda s: "generate_explanation" if s.get("requires_human_review") and not s.get("carrier_external_id") else "check_duplicate",
    )

    builder.add_conditional_edges(
        "check_duplicate",
        lambda s: "persist_decision" if s.get("decision") == "reject" else "resolve_entities",
    )

    builder.add_edge("resolve_entities", "select_contract")

    builder.add_conditional_edges(
        "select_contract",
        lambda s: "generate_explanation" if s.get("decision") == "dispute" else "run_validation",
    )

    builder.add_edge("run_validation", "compute_confidence")
    builder.add_edge("compute_confidence", "make_decision")

    builder.add_conditional_edges(
        "make_decision",
        lambda s: "generate_explanation",
    )

    builder.add_conditional_edges(
        "generate_explanation",
        lambda s: "human_review_interrupt" if (s.get("requires_human_review") and not s.get("decision")) else "persist_decision",
    )

    builder.add_edge("human_review_interrupt", "process_human_decision")
    builder.add_edge("process_human_decision", "generate_explanation")
    builder.add_edge("persist_decision", END)

    return builder
