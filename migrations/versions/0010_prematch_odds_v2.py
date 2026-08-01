"""Add isolated append-only pre-match odds observations.

Revision ID: 0010_prematch_odds_v2
Revises: 0009_match_history_team_identity
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_prematch_odds_v2"
down_revision: str | None = "0009_match_history_team_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prematch_odds_snapshots_v2",
        sa.Column("snapshot_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("odds_id", sa.Text(), nullable=False),
        sa.Column("odds_group_id", sa.Text(), nullable=False),
        sa.Column("market_type", sa.Text(), nullable=False),
        sa.Column("period", sa.Text(), nullable=False),
        sa.Column("side", sa.Text()),
        sa.Column("line", sa.Float()),
        sa.Column("outcome_key", sa.Text(), nullable=False),
        sa.Column("price", sa.Float(), nullable=False),
        sa.Column("status", sa.Text()),
        sa.Column("source_observed_at", sa.DateTime(timezone=True)),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "raybet_match_id",
            "odds_id",
            "observed_at",
            name="uq_prematch_odds_v2_observation",
        ),
        sa.CheckConstraint("raybet_match_id <> ''"),
        sa.CheckConstraint("odds_id <> '' AND odds_group_id <> ''"),
        sa.CheckConstraint("market_type <> '' AND period <> ''"),
        sa.CheckConstraint("outcome_key <> ''"),
        sa.CheckConstraint("price > 1"),
    )
    op.create_index(
        "idx_prematch_odds_v2_match_period_time",
        "prematch_odds_snapshots_v2",
        [
            "raybet_match_id",
            "period",
            sa.text("observed_at DESC"),
            sa.text("snapshot_id DESC"),
        ],
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION dli_reject_prematch_odds_snapshots_v2_mutation()
            RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'prematch_odds_snapshots_v2 is append-only'; END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER prematch_odds_snapshots_v2_append_only
            BEFORE UPDATE OR DELETE ON prematch_odds_snapshots_v2
            FOR EACH ROW
            EXECUTE FUNCTION dli_reject_prematch_odds_snapshots_v2_mutation()
            """
        )
    )


def downgrade() -> None:
    op.drop_table("prematch_odds_snapshots_v2")
    op.execute(
        sa.text("DROP FUNCTION dli_reject_prematch_odds_snapshots_v2_mutation()")
    )
