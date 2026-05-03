from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field


class FreightBillIngest(BaseModel):
    id: str = Field(..., description="External bill ID e.g. FB-2025-101")
    carrier_external_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("carrier_external_id", "carrier_id"),
        description="External carrier code e.g. CAR004. Stored internally as a carrier UUID foreign key.",
    )
    carrier_name: str = Field(..., alias="carrier_name")
    bill_number: str
    bill_date: date
    shipment_reference: Optional[str] = None
    lane: Optional[str] = None
    billed_weight_kg: Optional[float] = None
    rate_per_kg: Optional[float] = None
    base_charge: Optional[float] = None
    fuel_surcharge: Optional[float] = None
    gst_amount: Optional[float] = None
    total_amount: float
    billing_unit: Optional[str] = None

    model_config = {"populate_by_name": True}


class FreightBillResponse(BaseModel):
    id: UUID
    external_id: Optional[str]
    bill_number: str
    carrier_name: str
    status: str
    decision: Optional[str]
    confidence_score: Optional[float]
    decision_reason: Optional[str]
    evidence_chain: Optional[dict[str, Any]]
    langgraph_thread_id: Optional[str]
    reviewer_id: Optional[str]
    reviewer_decision: Optional[str]
    reviewer_notes: Optional[str]
    reviewed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
