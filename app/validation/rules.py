"""Deterministic validation rules — no LLM calls."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal


@dataclass
class ValidationResult:
    rule_name: str
    passed: bool
    severity: Literal["blocker", "warning", "info"]
    detail: str
    evidence: dict[str, Any] = field(default_factory=dict)


def _pct_drift(billed: float, contracted: float) -> float:
    if contracted == 0:
        return 0.0
    return abs(billed - contracted) / contracted * 100


class DuplicateBillRule:
    """Detect bills with same bill_number + carrier_id already in DB (not rejected)."""

    name = "duplicate_bill"

    def check(self, bill: dict, prior_bill_ids: list[str]) -> ValidationResult:
        if prior_bill_ids:
            return ValidationResult(
                rule_name=self.name,
                passed=False,
                severity="blocker",
                detail=f"Duplicate: bill_number '{bill['bill_number']}' already exists as {prior_bill_ids[0]}",
                evidence={"existing_ids": prior_bill_ids},
            )
        return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="No duplicate found")


class ContractDateValidityRule:
    """Bill date must fall within contract validity window."""

    name = "contract_date_validity"

    def check(self, bill_date: date, contract: dict) -> ValidationResult:
        valid_from = contract.get("valid_from")
        valid_to = contract.get("valid_to")
        if valid_from and valid_to:
            if valid_from <= bill_date <= valid_to:
                return ValidationResult(rule_name=self.name, passed=True, severity="info",
                                        detail="Bill date within contract window")
            days_outside = (bill_date - valid_to).days if bill_date > valid_to else (valid_from - bill_date).days
            return ValidationResult(
                rule_name=self.name,
                passed=False,
                severity="blocker",
                detail=f"Bill date {bill_date} outside contract window {valid_from}–{valid_to} ({days_outside} days)",
                evidence={"bill_date": str(bill_date), "valid_from": str(valid_from), "valid_to": str(valid_to), "days_outside": days_outside},
            )
        return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="No contract dates to validate")


class WeightOverbillingRule:
    """Total billed weight for a shipment must not exceed shipment total × 1.05."""

    name = "weight_overbilling"

    def check(self, billed_weight: float, shipment: dict, prior_billed_sum: float) -> ValidationResult:
        total_weight = shipment.get("total_weight_kg", 0)
        projected_total = prior_billed_sum + billed_weight
        allowed = total_weight * 1.05
        if projected_total <= allowed:
            return ValidationResult(
                rule_name=self.name, passed=True, severity="info",
                detail=f"Weight OK: {projected_total}kg billed of {total_weight}kg shipment",
                evidence={"shipment_total": total_weight, "prior_billed": prior_billed_sum,
                          "this_bill": billed_weight, "projected": projected_total},
            )
        excess = projected_total - total_weight
        return ValidationResult(
            rule_name=self.name,
            passed=False,
            severity="blocker",
            detail=f"Over-billing: {projected_total}kg claimed vs {total_weight}kg shipment (excess {excess:.1f}kg)",
            evidence={"shipment_total": total_weight, "prior_billed": prior_billed_sum,
                      "this_bill": billed_weight, "projected": projected_total, "excess_kg": excess},
        )


class RateDriftRule:
    """Billed rate must be within 2% of contracted rate (>10% becomes blocker)."""

    name = "rate_drift"

    def check(self, billed_rate: float | None, contract: dict) -> ValidationResult:
        if billed_rate is None:
            return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="No rate to validate")
        rate_type = contract.get("rate_type", "per_kg")
        if rate_type == "ftl":
            return ValidationResult(rule_name=self.name, passed=True, severity="info",
                                    detail="FTL contract — rate drift checked via UnitTypeMismatch rule")
        contracted_rate = contract.get("base_rate")
        if contracted_rate is None:
            return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="No contracted rate")
        drift = _pct_drift(billed_rate, float(contracted_rate))
        if drift <= 2.0:
            return ValidationResult(rule_name=self.name, passed=True, severity="info",
                                    detail=f"Rate drift {drift:.2f}% within tolerance")
        severity = "blocker" if drift > 10.0 else "warning"
        return ValidationResult(
            rule_name=self.name,
            passed=False,
            severity=severity,
            detail=f"Rate drift {drift:.2f}%: billed ₹{billed_rate}/kg vs contracted ₹{contracted_rate}/kg",
            evidence={"contracted_rate": float(contracted_rate), "billed_rate": billed_rate, "drift_pct": round(drift, 4)},
        )


class UnitTypeMismatchRule:
    """FTL contracts billed per-kg: attempt reconciliation against FTL flat rate."""

    name = "unit_type_mismatch"

    def check(self, bill: dict, contract: dict) -> ValidationResult:
        contract_type = contract.get("rate_type", "per_kg")
        bill_unit = (bill.get("billing_unit") or "kg").lower()
        contract_type_norm = "ftl" if contract_type == "ftl" else "kg"
        if contract_type_norm == bill_unit:
            return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="Unit types match")

        # FTL contract but billed per-kg
        if contract_type == "ftl" and bill_unit == "kg":
            flat_rate = contract.get("base_rate")
            alt_rate = contract.get("alternate_rate_per_kg")
            billed_weight = bill.get("billed_weight_kg", 0)
            billed_amount = bill.get("base_charge", 0) or 0

            if alt_rate and billed_weight:
                expected_per_kg = float(alt_rate) * float(billed_weight)
                drift = _pct_drift(float(billed_amount), expected_per_kg)
                if drift <= 5.0:
                    return ValidationResult(
                        rule_name=self.name, passed=False, severity="warning",
                        detail=f"FTL contract billed per-kg but reconciles within 5% (drift {drift:.2f}%)",
                        evidence={"contract_type": "ftl", "bill_unit": "kg", "expected": expected_per_kg,
                                  "billed": billed_amount, "drift_pct": drift},
                    )
                return ValidationResult(
                    rule_name=self.name, passed=False, severity="blocker",
                    detail=f"FTL contract billed per-kg and does not reconcile (drift {drift:.2f}%)",
                    evidence={"contract_type": "ftl", "bill_unit": "kg", "expected": expected_per_kg,
                              "billed": billed_amount, "drift_pct": drift},
                )
            elif flat_rate:
                drift = _pct_drift(float(billed_amount), float(flat_rate))
                severity = "warning" if drift <= 10.0 else "blocker"
                return ValidationResult(
                    rule_name=self.name, passed=False, severity=severity,
                    detail=f"FTL contract billed per-kg; vs flat rate drift {drift:.2f}%",
                    evidence={"flat_rate": float(flat_rate), "billed": billed_amount},
                )
        return ValidationResult(
            rule_name=self.name, passed=False, severity="warning",
            detail=f"Unit mismatch: contract={contract_type}, bill={bill_unit}",
            evidence={"contract_type": contract_type, "bill_unit": bill_unit},
        )


class FuelSurchargeRule:
    """Billed fuel surcharge must match contracted rate (accounting for mid-term revisions)."""

    name = "fuel_surcharge"

    def check(self, bill: dict, contract: dict) -> ValidationResult:
        base_charge = bill.get("base_charge") or 0
        billed_surcharge = bill.get("fuel_surcharge") or 0
        if base_charge == 0:
            return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="No base charge to compute surcharge against")

        bill_date = bill.get("bill_date")
        effective_date = contract.get("fuel_surcharge_effective_date")
        revised_pct = contract.get("fuel_surcharge_revised_pct")

        if effective_date and revised_pct and bill_date and bill_date >= effective_date:
            expected_pct = float(revised_pct)
        else:
            expected_pct = float(contract.get("fuel_surcharge_pct") or 0)

        expected_surcharge = float(base_charge) * expected_pct / 100
        drift = _pct_drift(float(billed_surcharge), expected_surcharge) if expected_surcharge else 0
        if drift <= 2.0:
            return ValidationResult(rule_name=self.name, passed=True, severity="info",
                                    detail=f"Fuel surcharge OK: expected {expected_pct}%, drift {drift:.2f}%")
        return ValidationResult(
            rule_name=self.name,
            passed=False,
            severity="warning",
            detail=f"Fuel surcharge mismatch: expected {expected_pct}% (₹{expected_surcharge:.2f}), billed ₹{billed_surcharge}",
            evidence={"expected_pct": expected_pct, "expected_amount": expected_surcharge,
                      "billed_amount": float(billed_surcharge), "effective_date": str(effective_date) if effective_date else None},
        )


class PartialDeliveryConsistencyRule:
    """For partial shipments: billed weight must not exceed remaining undelivered weight."""

    name = "partial_delivery_consistency"

    def check(self, billed_weight: float, shipment: dict, prior_billed_sum: float) -> ValidationResult:
        if shipment.get("status") not in ("partially_delivered", "partial"):
            return ValidationResult(rule_name=self.name, passed=True, severity="info",
                                    detail="Not a partial shipment")
        total = float(shipment.get("total_weight_kg", 0))
        remaining = total - prior_billed_sum
        if billed_weight <= remaining * 1.05:
            return ValidationResult(
                rule_name=self.name, passed=True, severity="info",
                detail=f"Partial claim OK: {billed_weight}kg of {remaining:.1f}kg remaining",
                evidence={"total": total, "prior_billed": prior_billed_sum, "remaining": remaining, "this_claim": billed_weight},
            )
        return ValidationResult(
            rule_name=self.name, passed=False, severity="warning",
            detail=f"Partial claim exceeds remaining: {billed_weight}kg > {remaining:.1f}kg remaining",
            evidence={"total": total, "prior_billed": prior_billed_sum, "remaining": remaining, "this_claim": billed_weight},
        )


class LaneConsistencyRule:
    """Bill lane must match the contract's lane."""

    name = "lane_consistency"

    def check(self, bill_lane: str | None, contract: dict) -> ValidationResult:
        if not bill_lane:
            return ValidationResult(rule_name=self.name, passed=True, severity="info", detail="No lane on bill to validate")
        contract_lane = contract.get("lane_code", "")
        # Normalize: strip -AIR suffix for comparison
        def norm(s: str) -> str:
            return s.upper().replace("-AIR", "").strip()
        if norm(bill_lane) == norm(contract_lane):
            return ValidationResult(rule_name=self.name, passed=True, severity="info",
                                    detail=f"Lane match: {bill_lane}")
        return ValidationResult(
            rule_name=self.name, passed=False, severity="warning",
            detail=f"Lane mismatch: bill={bill_lane}, contract={contract_lane}",
            evidence={"bill_lane": bill_lane, "contract_lane": contract_lane},
        )
