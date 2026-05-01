"""Computes a confidence score from validation results and entity match quality."""
from __future__ import annotations

from app.validation.rules import ValidationResult


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


class ConfidenceScorer:
    def compute(
        self,
        validation_results: list[ValidationResult],
        matched_contract: dict | None,
        matched_shipment: dict | None,
        matched_bol: dict | None,
        carrier_found: bool,
        llm_normalization_used: bool,
        billed_weight: float,
        shipment_weight: float | None,
        billed_rate: float | None,
        contracted_rate: float | None,
        bill_date_in_window: bool,
        prior_duplicate_count: int,
    ) -> tuple[float, dict]:
        # 1. Entity match score (weight=0.35)
        entity_levels = sum([carrier_found, matched_contract is not None,
                              matched_shipment is not None, matched_bol is not None])
        entity_score = [0.0, 0.30, 0.60, 0.85, 1.0][entity_levels]

        # 2. Rate accuracy score (weight=0.25)
        if contracted_rate and billed_rate and contracted_rate > 0:
            drift_frac = abs(billed_rate - contracted_rate) / contracted_rate
            rate_score = _clamp(1.0 - drift_frac / 0.05)
        else:
            rate_score = 0.5  # unknown

        # 3. Weight accuracy score (weight=0.20)
        if shipment_weight and billed_weight and shipment_weight > 0:
            ratio = billed_weight / shipment_weight
            if 0.95 <= ratio <= 1.05:
                weight_score = 1.0
            elif ratio > 1.05:
                weight_score = 0.0
            else:
                weight_score = 0.7
        else:
            weight_score = 0.5  # unknown

        # 4. Date validity score (weight=0.15)
        date_score = 1.0 if bill_date_in_window else 0.0

        # 5. Duplicate risk score (weight=0.05)
        dup_score = 0.0 if prior_duplicate_count > 0 else 1.0

        raw = (
            entity_score * 0.35
            + rate_score * 0.25
            + weight_score * 0.20
            + date_score * 0.15
            + dup_score * 0.05
        )

        # Penalty multipliers
        penalties: list[float] = []
        result_map = {r.rule_name: r for r in validation_results}

        unit_mismatch = result_map.get("unit_type_mismatch")
        if unit_mismatch and not unit_mismatch.passed:
            penalties.append(0.70)

        fuel_rule = result_map.get("fuel_surcharge")
        if fuel_rule and not fuel_rule.passed:
            penalties.append(0.85)

        if not matched_shipment and not matched_bol:
            penalties.append(0.80)

        if llm_normalization_used:
            penalties.append(0.90)

        penalty = 1.0
        for p in penalties:
            penalty *= p

        final = _clamp(raw * penalty)
        breakdown = {
            "entity_match": round(entity_score, 4),
            "rate_accuracy": round(rate_score, 4),
            "weight_accuracy": round(weight_score, 4),
            "date_validity": round(date_score, 4),
            "duplicate_risk": round(dup_score, 4),
            "raw_score": round(raw, 4),
            "penalty_multiplier": round(penalty, 4),
            "final_score": round(final, 4),
        }
        return final, breakdown
