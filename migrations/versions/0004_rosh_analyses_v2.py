"""Add append-only R.O.S.H. analyses.

Revision ID: 0004_rosh_analyses_v2
Revises: 0003_vision_observations_v2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_rosh_analyses_v2"
down_revision: str | None = "0003_vision_observations_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rosh_analyses_v2",
        sa.Column("analysis_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("map_number", sa.Integer(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.Column("formula_version", sa.Text(), nullable=False),
        sa.Column("relative_advantage_score", sa.Float()),
        sa.Column("radiant_score", sa.Float()),
        sa.Column("dire_score", sa.Float()),
        sa.Column("advantage_side", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("scoring_mode", sa.Text(), nullable=False),
        sa.Column("player_coverage_count", sa.Integer(), nullable=False),
        sa.Column("source_week", sa.BigInteger(), nullable=False),
        sa.Column("cache_week_start", sa.BigInteger(), nullable=False),
        sa.Column("source_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("factors_json", postgresql.JSONB(), nullable=False),
        sa.Column("source_ref_json", postgresql.JSONB(), nullable=False),
        sa.Column("evidence_hash", sa.String(length=64), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("length(trim(raybet_match_id)) > 0"),
        sa.CheckConstraint("map_number BETWEEN 1 AND 5"),
        sa.CheckConstraint("draft_version > 0"),
        sa.CheckConstraint("advantage_side IN ('radiant', 'dire', 'even', 'unknown')"),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1"),
        sa.CheckConstraint("scoring_mode IN ('pure', 'player_adjusted')"),
        sa.CheckConstraint("player_coverage_count BETWEEN 0 AND 10"),
        sa.CheckConstraint(
            "scoring_mode <> 'player_adjusted' OR player_coverage_count = 10"
        ),
        sa.CheckConstraint("evidence_hash ~ '^[0-9a-f]{64}$'"),
        sa.CheckConstraint("input_hash ~ '^[0-9a-f]{64}$'"),
        sa.UniqueConstraint(
            "raybet_match_id",
            "map_number",
            "draft_version",
            "formula_version",
            "input_hash",
            name="uq_rosh_analyses_v2_input",
        ),
    )
    op.create_index(
        "idx_rosh_analyses_v2_match_map_time",
        "rosh_analyses_v2",
        ["raybet_match_id", "map_number", sa.text("analyzed_at DESC")],
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION dli_reject_rosh_analysis_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'rosh_analyses_v2 is append-only';
            END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER rosh_analyses_v2_append_only
            BEFORE UPDATE OR DELETE ON rosh_analyses_v2
            FOR EACH ROW
            EXECUTE FUNCTION dli_reject_rosh_analysis_mutation()
            """
        )
    )


def downgrade() -> None:
    op.drop_table("rosh_analyses_v2")
    op.execute(sa.text("DROP FUNCTION dli_reject_rosh_analysis_mutation()"))
