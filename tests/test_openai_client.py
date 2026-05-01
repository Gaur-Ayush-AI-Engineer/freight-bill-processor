"""Tests for OpenAI client singleton and LLM calls."""
import pytest

from app.llm.client import get_client


def test_client_is_singleton():
    c1 = get_client()
    c2 = get_client()
    assert c1 is c2


def test_client_is_openai_async():
    from openai import AsyncOpenAI
    assert isinstance(get_client(), AsyncOpenAI)


@pytest.mark.live
async def test_explainer_returns_nonempty_string():
    """Real OpenAI call. Run with: pytest -m live"""
    from app.llm.explainer import generate_decision_explanation
    result = await generate_decision_explanation(
        bill_number="TEST-001",
        carrier_name="Safexpress",
        total_amount=16552.50,
        decision="auto_approve",
        confidence_score=0.92,
        confidence_breakdown={"entity_match": 1.0, "rate_accuracy": 1.0},
        validation_results=[{"rule_name": "rate_drift", "passed": True, "detail": ""}],
        contract_number="CC-2024-SFX-001",
        reviewer_notes=None,
    )
    assert isinstance(result, str)
    assert len(result) > 20


@pytest.mark.live
async def test_normalizer_live_openai_call():
    """Real OpenAI call — verifies API key and quota are working. Run with: pytest -m live"""
    from app.llm.normalizer import normalize_carrier_name
    known = [{"canonical_name": "Safexpress", "external_id": "CAR001", "aliases": ["SFX"], "db_id": "1"}]
    carrier, llm_used = await normalize_carrier_name("SFX Logistiks", known)
    assert llm_used is True
