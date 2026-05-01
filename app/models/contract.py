import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CarrierContract(Base):
    __tablename__ = "carrier_contracts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    carrier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("carriers.id"), nullable=False)
    contract_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    lane_origin: Mapped[str] = mapped_column(String(20), nullable=False)
    lane_destination: Mapped[str] = mapped_column(String(20), nullable=False)
    lane_code: Mapped[str] = mapped_column(String(30), nullable=False)

    rate_type: Mapped[str] = mapped_column(String(20), nullable=False)
    base_rate: Mapped[float | None] = mapped_column(Numeric(10, 4))
    unit_capacity_kg: Mapped[float | None] = mapped_column(Numeric(10, 2))
    alternate_rate_per_kg: Mapped[float | None] = mapped_column(Numeric(10, 4))
    min_charge: Mapped[float | None] = mapped_column(Numeric(12, 2))

    fuel_surcharge_pct: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    fuel_surcharge_revised_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    fuel_surcharge_effective_date: Mapped[date | None] = mapped_column(Date)

    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active")
    notes: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    carrier: Mapped["Carrier"] = relationship(back_populates="contracts")
    shipments: Mapped[list["Shipment"]] = relationship(back_populates="contract")
    freight_bills: Mapped[list["FreightBill"]] = relationship(back_populates="contract")
