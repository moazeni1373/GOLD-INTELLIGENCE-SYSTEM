"""Create AlgoSpecial historical candle staging table.

Revision ID: b7c4d2e91f60
Revises: e3a8271b3a14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b7c4d2e91f60"
down_revision: Union[str, Sequence[str], None] = "e3a8271b3a14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "algospecial_candle_staging",
        sa.Column(
            "staging_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "instrument_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("market.instruments.instrument_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evidence.sources.source_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("timeframe", sa.String(10), nullable=False),
        sa.Column("timestamp_raw", sa.String(40), nullable=False),
        sa.Column("timestamp_naive", sa.DateTime(timezone=False), nullable=False),
        sa.Column("open_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("high_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("low_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("close_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("tick_volume", sa.Numeric(24, 8), nullable=True),
        sa.Column("spread_raw", sa.Numeric(24, 8), nullable=True),
        sa.Column("source_file_path", sa.Text(), nullable=False),
        sa.Column("source_file_sha256", sa.String(64), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column(
            "raw_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "source_file_sha256",
            "source_row_number",
            name="uq_algospecial_staging_file_row",
        ),
        sa.CheckConstraint(
            "timeframe IN ('M1', 'M15')",
            name="chk_algospecial_staging_timeframe",
        ),
        sa.CheckConstraint(
            "open_price > 0 AND high_price > 0 "
            "AND low_price > 0 AND close_price > 0",
            name="chk_algospecial_staging_positive_prices",
        ),
        sa.CheckConstraint(
            "high_price >= GREATEST(open_price, close_price, low_price) "
            "AND low_price <= LEAST(open_price, close_price, high_price)",
            name="chk_algospecial_staging_ohlc",
        ),
        sa.CheckConstraint(
            "tick_volume IS NULL OR tick_volume >= 0",
            name="chk_algospecial_staging_tick_volume",
        ),
        sa.CheckConstraint(
            "spread_raw IS NULL OR spread_raw >= 0",
            name="chk_algospecial_staging_spread",
        ),
        schema="market",
    )

    op.create_index(
        "idx_algospecial_staging_symbol_time",
        "algospecial_candle_staging",
        ["symbol", "timeframe", "timestamp_naive"],
        schema="market",
    )

    op.create_index(
        "idx_algospecial_staging_source",
        "algospecial_candle_staging",
        ["source_id"],
        schema="market",
    )


def downgrade() -> None:
    op.drop_index(
        "idx_algospecial_staging_source",
        table_name="algospecial_candle_staging",
        schema="market",
    )
    op.drop_index(
        "idx_algospecial_staging_symbol_time",
        table_name="algospecial_candle_staging",
        schema="market",
    )
    op.drop_table("algospecial_candle_staging", schema="market")
