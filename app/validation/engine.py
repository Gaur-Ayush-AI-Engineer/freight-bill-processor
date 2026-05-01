"""Orchestrates all validation rules for a given freight bill context."""
from datetime import date

from app.validation.rules import (
    ContractDateValidityRule,
    DuplicateBillRule,
    FuelSurchargeRule,
    LaneConsistencyRule,
    PartialDeliveryConsistencyRule,
    RateDriftRule,
    UnitTypeMismatchRule,
    ValidationResult,
    WeightOverbillingRule,
)


class ValidationEngine:
    def run(
        self,
        bill: dict,
        contract: dict | None,
        shipment: dict | None,
        prior_bill_ids: list[str],
        prior_billed_sum: float,
    ) -> list[ValidationResult]:
        results: list[ValidationResult] = []
        bill_date = bill.get("bill_date")
        if isinstance(bill_date, str):
            bill_date = date.fromisoformat(bill_date)

        results.append(DuplicateBillRule().check(bill, prior_bill_ids))

        if contract:
            results.append(ContractDateValidityRule().check(bill_date, contract))
            results.append(RateDriftRule().check(bill.get("rate_per_kg"), contract))
            results.append(UnitTypeMismatchRule().check(bill, contract))
            results.append(FuelSurchargeRule().check({**bill, "bill_date": bill_date}, contract))
            results.append(LaneConsistencyRule().check(bill.get("lane"), contract))

        if shipment:
            billed_weight = float(bill.get("billed_weight_kg") or 0)
            results.append(WeightOverbillingRule().check(billed_weight, shipment, prior_billed_sum))
            results.append(PartialDeliveryConsistencyRule().check(billed_weight, shipment, prior_billed_sum))

        return results
