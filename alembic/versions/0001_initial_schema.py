"""initial schema

Revision ID: 0001
Revises:
Create Date: 2025-04-29
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    op.create_table(
        "carriers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("external_id", sa.String(20), unique=True, nullable=False),
        sa.Column("code", sa.String(20), unique=True, nullable=False),
        sa.Column("canonical_name", sa.String(200), nullable=False),
        sa.Column("gstin", sa.String(20)),
        sa.Column("bank_account", sa.String(50)),
        sa.Column("aliases", postgresql.ARRAY(sa.String)),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "carrier_contracts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("carrier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("carriers.id"), nullable=False),
        sa.Column("contract_number", sa.String(50), unique=True, nullable=False),
        sa.Column("lane_origin", sa.String(20), nullable=False),
        sa.Column("lane_destination", sa.String(20), nullable=False),
        sa.Column("lane_code", sa.String(30), nullable=False),
        sa.Column("rate_type", sa.String(20), nullable=False),
        sa.Column("base_rate", sa.Numeric(10, 4)),
        sa.Column("unit_capacity_kg", sa.Numeric(10, 2)),
        sa.Column("alternate_rate_per_kg", sa.Numeric(10, 4)),
        sa.Column("min_charge", sa.Numeric(12, 2)),
        sa.Column("fuel_surcharge_pct", sa.Numeric(5, 2), server_default="0"),
        sa.Column("fuel_surcharge_revised_pct", sa.Numeric(5, 2)),
        sa.Column("fuel_surcharge_effective_date", sa.Date),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_to", sa.Date, nullable=False),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("notes", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "shipments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("shipment_ref", sa.String(50), unique=True, nullable=False),
        sa.Column("carrier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("carriers.id"), nullable=False),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("carrier_contracts.id")),
        sa.Column("lane_code", sa.String(30), nullable=False),
        sa.Column("lane_origin", sa.String(20), nullable=False),
        sa.Column("lane_destination", sa.String(20), nullable=False),
        sa.Column("total_weight_kg", sa.Numeric(10, 2), nullable=False),
        sa.Column("shipment_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(20), server_default="in_transit"),
        sa.Column("notes", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "bills_of_lading",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("bol_ref", sa.String(50), unique=True, nullable=False),
        sa.Column("shipment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("delivery_date", sa.Date),
        sa.Column("actual_weight_kg", sa.Numeric(10, 2), nullable=False),
        sa.Column("notes", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "freight_bills",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("external_id", sa.String(50), unique=True),
        sa.Column("bill_number", sa.String(100), nullable=False),
        sa.Column("carrier_name_raw", sa.String(200), nullable=False),
        sa.Column("carrier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("carriers.id")),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("carrier_contracts.id")),
        sa.Column("shipment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("shipments.id")),
        sa.Column("bol_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("bills_of_lading.id")),
        sa.Column("shipment_ref_raw", sa.String(50)),
        sa.Column("lane", sa.String(30)),
        sa.Column("billed_weight_kg", sa.Numeric(10, 2)),
        sa.Column("rate_per_kg", sa.Numeric(10, 4)),
        sa.Column("base_charge", sa.Numeric(12, 2)),
        sa.Column("fuel_surcharge", sa.Numeric(12, 2)),
        sa.Column("gst_amount", sa.Numeric(12, 2)),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("bill_date", sa.Date, nullable=False),
        sa.Column("billing_unit", sa.String(20)),
        sa.Column("status", sa.String(30), server_default="pending"),
        sa.Column("decision", sa.String(30)),
        sa.Column("confidence_score", sa.Numeric(5, 4)),
        sa.Column("decision_reason", sa.Text),
        sa.Column("evidence_chain", postgresql.JSONB),
        sa.Column("langgraph_thread_id", sa.String(200)),
        sa.Column("reviewer_id", sa.String(100)),
        sa.Column("reviewer_decision", sa.String(30)),
        sa.Column("reviewer_notes", sa.Text),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "billed_weight_ledger",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("shipment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("freight_bill_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("freight_bills.id"), nullable=False),
        sa.Column("weight_kg", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "review_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("freight_bill_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("freight_bills.id"), nullable=False),
        sa.Column("event_type", sa.String(30), nullable=False),
        sa.Column("actor", sa.String(100)),
        sa.Column("payload", postgresql.JSONB),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Useful indexes
    op.create_index("ix_freight_bills_status", "freight_bills", ["status"])
    op.create_index("ix_freight_bills_bill_number_carrier", "freight_bills", ["bill_number", "carrier_id"])
    op.create_index("ix_billed_weight_ledger_shipment", "billed_weight_ledger", ["shipment_id"])


def downgrade() -> None:
    op.drop_table("review_events")
    op.drop_table("billed_weight_ledger")
    op.drop_table("freight_bills")
    op.drop_table("bills_of_lading")
    op.drop_table("shipments")
    op.drop_table("carrier_contracts")
    op.drop_table("carriers")
