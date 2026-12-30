"""Create append-only gold reserve observations.

Revision ID: d4a9c1e7f2b6
Revises: b7c4d2e91f60
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d4a9c1e7f2b6"
down_revision: Union[str, Sequence[str], None] = "b7c4d2e91f60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS fundamentals")
    op.create_table(
        "gold_reserve_observations",
        sa.Column("observation_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("evidence.sources.source_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("evidence.evidence_items.evidence_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("country_iso3", sa.String(3), nullable=False),
        sa.Column("country_name", sa.String(160), nullable=False),
        sa.Column("reporting_entity", sa.String(200)),
        sa.Column("metric_code", sa.String(50), nullable=False),
        sa.Column("reported_value", sa.Numeric(24, 8), nullable=False),
        sa.Column("reported_unit", sa.String(30), nullable=False),
        sa.Column("value_tonnes", sa.Numeric(24, 8)),
        sa.Column("reserve_share_pct", sa.Numeric(9, 6)),
        sa.Column("valuation_value", sa.Numeric(24, 8)),
        sa.Column("valuation_currency", sa.String(3)),
        sa.Column("reference_date", sa.Date(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("source_release", sa.String(120), nullable=False, server_default=""),
        sa.Column("source_row_key", sa.String(200)),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("source_id", "country_iso3", "metric_code", "reference_date",
                            "source_release", "content_hash",
                            name="uq_gold_reserve_observation_vintage_hash"),
        sa.CheckConstraint("country_iso3 ~ '^[A-Z]{3}$'", name="chk_gold_reserve_country_iso3"),
        sa.CheckConstraint("reported_value >= 0", name="chk_gold_reserve_reported_value_nonnegative"),
        sa.CheckConstraint("value_tonnes IS NULL OR value_tonnes >= 0",
                           name="chk_gold_reserve_tonnes_nonnegative"),
        sa.CheckConstraint("reserve_share_pct IS NULL OR (reserve_share_pct >= 0 AND reserve_share_pct <= 100)",
                           name="chk_gold_reserve_share_pct"),
        sa.CheckConstraint("valuation_value IS NULL OR valuation_value >= 0",
                           name="chk_gold_reserve_valuation_nonnegative"),
        sa.CheckConstraint("(valuation_value IS NULL AND valuation_currency IS NULL) OR "
                            "(valuation_value IS NOT NULL AND valuation_currency ~ '^[A-Z]{3}$')",
                           name="chk_gold_reserve_valuation_currency"),
        schema="fundamentals",
    )
    op.create_index("idx_gold_reserve_country_reference", "gold_reserve_observations",
                    ["country_iso3", "reference_date"], schema="fundamentals")
    op.create_index("idx_gold_reserve_source_release", "gold_reserve_observations",
                    ["source_id", "source_release"], schema="fundamentals")
    op.create_index("idx_gold_reserve_evidence", "gold_reserve_observations",
                    ["evidence_id"], schema="fundamentals")


def downgrade() -> None:
    op.drop_index("idx_gold_reserve_evidence", table_name="gold_reserve_observations", schema="fundamentals")
    op.drop_index("idx_gold_reserve_source_release", table_name="gold_reserve_observations", schema="fundamentals")
    op.drop_index("idx_gold_reserve_country_reference", table_name="gold_reserve_observations", schema="fundamentals")
    op.drop_table("gold_reserve_observations", schema="fundamentals")
