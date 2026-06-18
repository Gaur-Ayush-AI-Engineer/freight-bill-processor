"""Tests for make_decision node — verifies all decision threshold branches."""
import pytest

from app.agent.nodes import make_decision


def _vr(rule_name, passed, severity="info"):
    return {"rule_name": rule_name, "passed": passed, "severity": severity, "detail": "", "evidence": {}}


def _state(score, validation_results=None, decision=None):
    state = {
        "freight_bill_raw": {"bill_number": "TEST-001"},
        "confidence_score": score,
        "validation_results": validation_results or [],
    }
    if decision:
        state["decision"] = decision
    return state


async def test_high_score_no_warnings_auto_approve():
    result = await make_decision(_state(0.90))
    assert result["decision"] == "auto_approve"


async def test_exact_threshold_085_no_warnings_auto_approve():
    result = await make_decision(_state(0.85))
    assert result["decision"] == "auto_approve"


async def test_high_score_with_warnings_requires_human_review():
    vrs = [_vr("fuel_surcharge", False, "warning")]
    result = await make_decision(_state(0.90, vrs))
    assert result.get("requires_human_review") is True
    assert "decision" not in result or result.get("decision") is None


async def test_mid_score_requires_human_review():
    result = await make_decision(_state(0.75))
    assert result.get("requires_human_review") is True
    assert "decision" not in result or result.get("decision") is None


async def test_low_score_requires_human_review():
    result = await make_decision(_state(0.40))
    assert result.get("requires_human_review") is True
    assert "decision" not in result or result.get("decision") is None


async def test_blocker_always_disputes_regardless_of_score():
    vrs = [_vr("weight_overbilling", False, "blocker")]
    result = await make_decision(_state(0.95, vrs))
    assert result["decision"] == "dispute"


async def test_existing_human_review_request_is_preserved():
    state = _state(0.90)
    state["requires_human_review"] = True
    state["human_review_reason"] = "Multiple overlapping contracts"
    result = await make_decision(state)
    assert result.get("requires_human_review") is True
    assert result["human_review_reason"] == "Multiple overlapping contracts"
    assert "decision" not in result or result.get("decision") is None


async def test_decision_already_set_upstream_returns_empty():
    state = _state(0.90, decision="escalate")
    result = await make_decision(state)
    assert result == {}
