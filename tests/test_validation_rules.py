"""Unit tests for validation rules — one per seed data scenario."""
from datetime import date

import pytest

from app.validation.rules import (
    ContractDateValidityRule,
    DuplicateBillRule,
    FuelSurchargeRule,
    LaneConsistencyRule,
    PartialDeliveryConsistencyRule,
    RateDriftRule,
    UnitTypeMismatchRule,
    WeightOverbillingRule,
)


# --- FB-2025-101: Clean match (all rules pass) ---

def test_duplicate_rule_passes_no_prior():
    result = DuplicateBillRule().check({"bill_number": "SFX/2025/00234"}, prior_bill_ids=[])
    assert result.passed

def test_contract_date_valid():
    contract = {"valid_from": date(2024, 1, 1), "valid_to": date(2025, 12, 31)}
    result = ContractDateValidityRule().check(date(2025, 2, 12), contract)
    assert result.passed

def test_rate_drift_zero():
    contract = {"rate_type": "per_kg", "base_rate": 15.00}
    result = RateDriftRule().check(15.00, contract)
    assert result.passed


# --- FB-2025-104: Over-billing ---

def test_weight_overbilling_detected():
    shipment = {"total_weight_kg": 2000}
    # 800 already billed, now claiming 1500 → total 2300 > 2000×1.05
    result = WeightOverbillingRule().check(1500, shipment, prior_billed_sum=800)
    assert not result.passed
    assert result.severity == "blocker"
    assert result.evidence["excess_kg"] > 0


# --- FB-2025-105: Rate drift ---

def test_rate_drift_warning():
    contract = {"rate_type": "per_kg", "base_rate": 8.00}
    result = RateDriftRule().check(8.70, contract)
    assert not result.passed
    assert result.severity == "warning"
    assert abs(result.evidence["drift_pct"] - 8.75) < 0.01


# --- FB-2025-106: Expired contract ---

def test_contract_date_expired():
    contract = {"valid_from": date(2023, 7, 1), "valid_to": date(2024, 6, 30)}
    result = ContractDateValidityRule().check(date(2025, 3, 20), contract)
    assert not result.passed
    assert result.severity == "blocker"


# --- FB-2025-107: Unit of measure mismatch ---

def test_unit_mismatch_ftl_billed_per_kg():
    contract = {"rate_type": "ftl", "base_rate": 48000.0, "alternate_rate_per_kg": 6.50}
    bill = {"billed_weight_kg": 7800, "base_charge": 50700.0, "billing_unit": "kg"}
    result = UnitTypeMismatchRule().check(bill, contract)
    assert not result.passed
    # Should be warning (reconciles within 5% since 7800 × 6.50 = 50700)
    assert result.severity == "warning"


# --- FB-2025-108: Fuel surcharge revision ---

def test_fuel_surcharge_revised_rate():
    contract = {
        "fuel_surcharge_pct": 12,
        "fuel_surcharge_revised_pct": 18,
        "fuel_surcharge_effective_date": date(2024, 10, 1),
    }
    bill = {
        "base_charge": 21250.0,
        "fuel_surcharge": 3825.0,  # 18% of 21250 = 3825 — correct
        "bill_date": date(2024, 11, 20),
    }
    result = FuelSurchargeRule().check(bill, contract)
    assert result.passed  # 18% applied correctly


def test_fuel_surcharge_old_rate_before_revision():
    contract = {
        "fuel_surcharge_pct": 12,
        "fuel_surcharge_revised_pct": 18,
        "fuel_surcharge_effective_date": date(2024, 10, 1),
    }
    bill = {
        "base_charge": 21250.0,
        "fuel_surcharge": 2550.0,  # 12% of 21250 — using old rate after revision
        "bill_date": date(2024, 11, 20),
    }
    result = FuelSurchargeRule().check(bill, contract)
    assert not result.passed  # should have been 18%


# --- FB-2025-109: Duplicate bill ---

def test_duplicate_bill_detected():
    result = DuplicateBillRule().check(
        {"bill_number": "SFX/2025/00234"},
        prior_bill_ids=["some-existing-id"]
    )
    assert not result.passed
    assert result.severity == "blocker"


# --- FB-2025-103: Partial delivery (valid) ---

def test_partial_delivery_valid():
    shipment = {"status": "partially_delivered", "total_weight_kg": 2000}
    # 0 already billed, claiming 800 of 2000 remaining — valid
    result = PartialDeliveryConsistencyRule().check(800, shipment, prior_billed_sum=0)
    assert result.passed


# --- Lane consistency ---

def test_lane_mismatch():
    contract = {"lane_code": "DEL-BOM"}
    result = LaneConsistencyRule().check("DEL-BLR", contract)
    assert not result.passed


def test_lane_air_normalized():
    contract = {"lane_code": "DEL-BOM-AIR"}
    result = LaneConsistencyRule().check("DEL-BOM-AIR", contract)
    assert result.passed
