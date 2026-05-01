import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class FreightBill(Base):
    __tablename__ = "freight_bills"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str | None] = mapped_column(String(50), unique=True)
    bill_number: Mapped[str] = mapped_column(String(100), nullable=False)
    carrier_name_raw: Mapped[str] = mapped_column(String(200), nullable=False)
    carrier_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("carriers.id"))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("carrier_contracts.id"))
    shipment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("shipments.id"))
    bol_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("bills_of_lading.id"))
    shipment_ref_raw: Mapped[str | None] = mapped_column(String(50))
    lane: Mapped[str | None] = mapped_column(String(30))
    billed_weight_kg: Mapped[float | None] = mapped_column(Numeric(10, 2))
    rate_per_kg: Mapped[float | None] = mapped_column(Numeric(10, 4))
    base_charge: Mapped[float | None] = mapped_column(Numeric(12, 2))
    fuel_surcharge: Mapped[float | None] = mapped_column(Numeric(12, 2))
    gst_amount: Mapped[float | None] = mapped_column(Numeric(12, 2))
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    billing_unit: Mapped[str | None] = mapped_column(String(20))

    status: Mapped[str] = mapped_column(String(30), default="pending")
    decision: Mapped[str | None] = mapped_column(String(30))
    confidence_score: Mapped[float | None] = mapped_column(Numeric(5, 4))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    evidence_chain: Mapped[dict | None] = mapped_column(JSONB)
    langgraph_thread_id: Mapped[str | None] = mapped_column(String(200))

    reviewer_id: Mapped[str | None] = mapped_column(String(100))
    reviewer_decision: Mapped[str | None] = mapped_column(String(30))
    reviewer_notes: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    carrier: Mapped["Carrier"] = relationship(back_populates="freight_bills")
    contract: Mapped["CarrierContract"] = relationship(back_populates="freight_bills")
    shipment: Mapped["Shipment"] = relationship(back_populates="freight_bills")
    bol: Mapped["BillOfLading"] = relationship(back_populates="freight_bills")
    weight_ledger: Mapped[list["BilledWeightLedger"]] = relationship(back_populates="freight_bill")
    review_events: Mapped[list["ReviewEvent"]] = relationship(back_populates="freight_bill")


class BilledWeightLedger(Base):
    __tablename__ = "billed_weight_ledger"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("shipments.id"), nullable=False)
    freight_bill_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("freight_bills.id"), nullable=False)
    weight_kg: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    shipment: Mapped["Shipment"] = relationship(back_populates="weight_ledger")
    freight_bill: Mapped["FreightBill"] = relationship(back_populates="weight_ledger")
