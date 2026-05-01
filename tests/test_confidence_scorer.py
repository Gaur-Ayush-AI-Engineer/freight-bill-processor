"""Tests for the confidence scorer."""
import pytest

from app.validation.scoring import ConfidenceScorer


def _mock_vr(rule_name, passed, severity="info"):
    class _VR:
        pass
    vr = _VR()
    vr.rule_name = rule_name
    vr.passed = passed
    vr.severity = severity
    vr.detail = ""
    vr.evidence = {}
    return vr


@pytest.fixture
def scorer():
    return ConfidenceScorer()


def test_perfect_match_high_confidence(scorer):
    """Clean match should yield confidence >= 0.85."""
    vrs = [
        _mock_vr("duplicate_bill", True),
        _mock_vr("contract_date_validity", True),
        _mock_vr("rate_drift", True),
        _mock_vr("weight_overbilling", True),
        _mock_vr("fuel_surcharge", True),
        _mock_vr("lane_consistency", True),
    ]
    score, breakdown = scorer.compute(
        validation_results=vrs,
        matched_contract={"contract_number": "CC-001"},
        matched_shipment={"total_weight_kg": 850},
        matched_bol={"bol_ref": "BOL-001"},
        carrier_found=True,
        llm_normalization_used=False,
        billed_weight=850,
        shipment_weight=850,
        billed_rate=15.0,
        contracted_rate=15.0,
        bill_date_in_window=True,
        prior_duplicate_count=0,
    )
    assert score >= 0.85
    assert breakdown["entity_match"] == 1.0


def test_overbilling_reduces_score(scorer):
    """Weight mismatch (overbilling) should drop weight component to 0."""
    vrs = [_mock_vr("weight_overbilling", False, "blocker")]
    score, breakdown = scorer.compute(
        validation_results=vrs,
        matched_contract={"contract_number": "CC-001"},
        matched_shipment={"total_weight_kg": 2000},
        matched_bol=None,
        carrier_found=True,
        llm_normalization_used=False,
        billed_weight=2300,
        shipment_weight=2000,
        billed_rate=12.5,
        contracted_rate=12.5,
        bill_date_in_window=True,
        prior_duplicate_count=0,
    )
    assert breakdown["weight_accuracy"] == 0.0


def test_unit_mismatch_penalty_applied(scorer):
    """Unit mismatch penalty (×0.70) should reduce final score."""
    vrs = [_mock_vr("unit_type_mismatch", False, "warning")]
    score_with_penalty, _ = scorer.compute(
        validation_results=vrs,
        matched_contract={"contract_number": "CC-001"},
        matched_shipment={"total_weight_kg": 8000},
        matched_bol=None,
        carrier_found=True,
        llm_normalization_used=False,
        billed_weight=7800,
        shipment_weight=8000,
        billed_rate=None,
        contracted_rate=None,
        bill_date_in_window=True,
        prior_duplicate_count=0,
    )
    score_without_penalty, _ = scorer.compute(
        validation_results=[],
        matched_contract={"contract_number": "CC-001"},
        matched_shipment={"total_weight_kg": 8000},
        matched_bol=None,
        carrier_found=True,
        llm_normalization_used=False,
        billed_weight=7800,
        shipment_weight=8000,
        billed_rate=None,
        contracted_rate=None,
        bill_date_in_window=True,
        prior_duplicate_count=0,
    )
    assert score_with_penalty < score_without_penalty
