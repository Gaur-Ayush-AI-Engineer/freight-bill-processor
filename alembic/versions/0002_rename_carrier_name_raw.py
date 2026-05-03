"""rename carrier_name_raw to carrier_name

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-03
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'freight_bills'
                  AND column_name = 'carrier_name_raw'
            )
            AND NOT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'freight_bills'
                  AND column_name = 'carrier_name'
            ) THEN
                ALTER TABLE freight_bills RENAME COLUMN carrier_name_raw TO carrier_name;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'freight_bills'
                  AND column_name = 'carrier_name'
            )
            AND NOT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'freight_bills'
                  AND column_name = 'carrier_name_raw'
            ) THEN
                ALTER TABLE freight_bills RENAME COLUMN carrier_name TO carrier_name_raw;
            END IF;
        END $$;
        """
    )
