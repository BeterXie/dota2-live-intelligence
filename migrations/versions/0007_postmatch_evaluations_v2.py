"""Add append-only post-match results and strategy evaluations.

Revision ID: 0007_postmatch_evaluations_v2
Revises: 0006_strategy_recommendations_v2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_postmatch_evaluations_v2"
down_revision: str | None = "0006_strategy_recommendations_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "postmatch_results_v2",
        sa.Column("result_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("map_number", sa.Integer(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("winner_side", sa.Text()),
        sa.Column("raybet_winner_side", sa.Text()),
        sa.Column("opendota_winner_side", sa.Text()),
        sa.Column("dota_match_id", sa.BigInteger()),
        sa.Column("duration_seconds", sa.Integer()),
        sa.Column("radiant_kills", sa.Integer()),
        sa.Column("dire_kills", sa.Integer()),
        sa.Column("blockers_json", postgresql.JSONB(), nullable=False),
        sa.Column("raybet_evidence_hash", sa.String(64), nullable=False),
        sa.Column("opendota_evidence_hash", sa.String(64)),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("map_number BETWEEN 1 AND 5"),
        sa.CheckConstraint("draft_version > 0"),
        sa.CheckConstraint("status IN ('pending', 'confirmed', 'conflict')"),
        sa.CheckConstraint("winner_side IS NULL OR winner_side IN ('radiant', 'dire')"),
        sa.CheckConstraint(
            "raybet_winner_side IS NULL OR raybet_winner_side IN ('radiant', 'dire')"
        ),
        sa.CheckConstraint(
            "opendota_winner_side IS NULL "
            "OR opendota_winner_side IN ('radiant', 'dire')"
        ),
        sa.UniqueConstraint(
            "raybet_match_id",
            "map_number",
            "input_hash",
            name="uq_postmatch_results_v2_input",
        ),
    )
    op.create_index(
        "idx_postmatch_results_v2_match_map_time",
        "postmatch_results_v2",
        ["raybet_match_id", "map_number", sa.text("observed_at DESC")],
    )
    op.create_table(
        "strategy_evaluations_v2",
        sa.Column("evaluation_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "recommendation_id",
            sa.BigInteger(),
            sa.ForeignKey("strategy_recommendations_v2.recommendation_id"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "result_id",
            sa.BigInteger(),
            sa.ForeignKey("postmatch_results_v2.result_id"),
            nullable=False,
        ),
        sa.Column("dota_match_id", sa.BigInteger(), nullable=False),
        sa.Column("final_winner_side", sa.Text(), nullable=False),
        sa.Column("recommendation_correct", sa.Boolean()),
        sa.Column("closing_price", sa.Float()),
        sa.Column("maximum_favorable_price", sa.Float()),
        sa.Column("maximum_adverse_price", sa.Float()),
        sa.Column("result_json", postgresql.JSONB(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("final_winner_side IN ('radiant', 'dire')"),
    )
    for table in ("postmatch_results_v2", "strategy_evaluations_v2"):
        function = f"dli_reject_{table}_mutation"
        trigger = f"{table}_append_only"
        op.execute(
            sa.text(
                f"""
                CREATE FUNCTION {function}() RETURNS trigger AS $$
                BEGIN RAISE EXCEPTION '{table} is append-only'; END;
                $$ LANGUAGE plpgsql
                """
            )
        )
        op.execute(
            sa.text(
                f"""
                CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION {function}()
                """
            )
        )


def downgrade() -> None:
    for table in ("strategy_evaluations_v2", "postmatch_results_v2"):
        op.drop_table(table)
        op.execute(sa.text(f"DROP FUNCTION dli_reject_{table}_mutation()"))
