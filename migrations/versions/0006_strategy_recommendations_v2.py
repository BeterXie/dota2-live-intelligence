"""Add append-only strategy recommendations.

Revision ID: 0006_strategy_recommendations_v2
Revises: 0005_vision_economy_evidence
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_strategy_recommendations_v2"
down_revision: str | None = "0005_vision_economy_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "strategy_recommendations_v2",
        sa.Column(
            "recommendation_id", sa.BigInteger(), sa.Identity(), primary_key=True
        ),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("map_number", sa.Integer(), nullable=False),
        sa.Column("strategy_version", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("recommended_side", sa.Text()),
        sa.Column("market_type", sa.Text()),
        sa.Column("minimum_price", sa.Float()),
        sa.Column("observed_price", sa.Float()),
        sa.Column("model_probability", sa.Float()),
        sa.Column("market_probability", sa.Float()),
        sa.Column("edge", sa.Float()),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.Text(), nullable=False),
        sa.Column("reasons_json", postgresql.JSONB(), nullable=False),
        sa.Column("warnings_json", postgresql.JSONB(), nullable=False),
        sa.Column("context_ref_json", postgresql.JSONB(), nullable=False),
        sa.Column("context_hash", sa.String(length=64), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("length(trim(raybet_match_id)) > 0"),
        sa.CheckConstraint("map_number BETWEEN 1 AND 5"),
        sa.CheckConstraint(
            "action IN ('no_action', 'observe', 'consider_bet', 'avoid')"
        ),
        sa.CheckConstraint("recommended_side IN ('radiant', 'dire')"),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1"),
        sa.CheckConstraint("risk_level IN ('low', 'medium', 'high')"),
        sa.CheckConstraint("minimum_price IS NULL OR minimum_price > 1"),
        sa.CheckConstraint("observed_price IS NULL OR observed_price > 1"),
        sa.CheckConstraint(
            "model_probability IS NULL OR model_probability BETWEEN 0 AND 1"
        ),
        sa.CheckConstraint(
            "market_probability IS NULL OR market_probability BETWEEN 0 AND 1"
        ),
        sa.CheckConstraint("context_hash ~ '^[0-9a-f]{64}$'"),
        sa.UniqueConstraint(
            "raybet_match_id",
            "map_number",
            "strategy_version",
            "context_hash",
            name="uq_strategy_recommendations_v2_context",
        ),
    )
    op.create_index(
        "idx_strategy_recommendations_v2_match_map_time",
        "strategy_recommendations_v2",
        ["raybet_match_id", "map_number", sa.text("decided_at DESC")],
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION dli_reject_strategy_recommendation_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'strategy_recommendations_v2 is append-only';
            END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER strategy_recommendations_v2_append_only
            BEFORE UPDATE OR DELETE ON strategy_recommendations_v2
            FOR EACH ROW
            EXECUTE FUNCTION dli_reject_strategy_recommendation_mutation()
            """
        )
    )


def downgrade() -> None:
    op.drop_table("strategy_recommendations_v2")
    op.execute(sa.text("DROP FUNCTION dli_reject_strategy_recommendation_mutation()"))
