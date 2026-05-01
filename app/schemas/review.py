from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


class ReviewDecision(BaseModel):
    decision: Literal["approve", "dispute", "flag_for_review", "reject"]
    reviewer_id: str = "ops_reviewer"
    notes: Optional[str] = None


class ReviewQueueItem(BaseModel):
    freight_bill_id: str
    external_id: Optional[str]
    bill_number: str
    carrier_name: str
    total_amount: float
    lane: Optional[str]
    confidence_score: Optional[float]
    decision_reason: Optional[str]
    enqueued_at: str

    model_config = {"from_attributes": True}
