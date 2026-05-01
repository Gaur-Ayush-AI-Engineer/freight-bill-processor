import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    shipment_ref: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    carrier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("carriers.id"), nullable=False)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("carrier_contracts.id"))
    lane_code: Mapped[str] = mapped_column(String(30), nullable=False)
    lane_origin: Mapped[str] = mapped_column(String(20), nullable=False)
    lane_destination: Mapped[str] = mapped_column(String(20), nullable=False)
    total_weight_kg: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    shipment_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="in_transit")
    notes: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    carrier: Mapped["Carrier"] = relationship(back_populates="shipments")
    contract: Mapped["CarrierContract"] = relationship(back_populates="shipments")
    bols: Mapped[list["BillOfLading"]] = relationship(back_populates="shipment")
    freight_bills: Mapped[list["FreightBill"]] = relationship(back_populates="shipment")
    weight_ledger: Mapped[list["BilledWeightLedger"]] = relationship(back_populates="shipment")
