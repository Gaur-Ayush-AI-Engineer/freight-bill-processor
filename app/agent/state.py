from __future__ import annotations

from typing import Annotated, Any, Literal, Optional
from typing_extensions import TypedDict
import operator


class AgentState(TypedDict, total=False):
    # Input
    freight_bill_id: str
    freight_bill_db_id: str
    freight_bill_raw: dict

    # Entity resolution
    carrier_canonical: Optional[str]
    carrier_external_id: Optional[str]
    carrier_db_id: Optional[str]
    llm_normalization_used: bool
    known_carriers: list[dict]

    matched_contracts: list[dict]
    selected_contract: Optional[dict]
    matched_shipment: Optional[dict]
    matched_bols: list[dict]
    prior_billed_sum: float
    prior_bill_ids: list[str]

    # Validation
    validation_results: Annotated[list[dict], operator.add]
    confidence_score: float
    confidence_breakdown: dict[str, Any]

    # Decision
    decision: Optional[Literal["auto_approve", "flag_for_review", "dispute", "reject", "escalate"]]
    decision_reason: str
    evidence_chain: list[dict]
    llm_explanation: Optional[str]

    # Human review
    requires_human_review: bool
    human_review_reason: str
    reviewer_decision: Optional[str]
    reviewer_notes: Optional[str]

    # Control
    error: Optional[str]
    processing_stage: str
