"""Add safe append-only Vision observations.

Revision ID: 0003_vision_observations_v2
Revises: 0002_stream_observations_v2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_vision_observations_v2"
down_revision: str | None = "0002_stream_observations_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vision_observations_v2",
        sa.Column("observation_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("map_number", sa.Integer(), nullable=False),
        sa.Column("game_time_seconds", sa.Integer(), nullable=False),
        sa.Column("radiant_networth", sa.BigInteger(), nullable=False),
        sa.Column("dire_networth", sa.BigInteger(), nullable=False),
        sa.Column("radiant_kills", sa.Integer()),
        sa.Column("dire_kills", sa.Integer()),
        sa.Column("is_paused", sa.Boolean()),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("acceptance", sa.Text(), nullable=False),
        sa.Column("frame_sha256", sa.String(length=64), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("length(trim(raybet_match_id)) > 0"),
        sa.CheckConstraint("map_number BETWEEN 1 AND 5"),
        sa.CheckConstraint("game_time_seconds >= 0"),
        sa.CheckConstraint("radiant_networth >= 0"),
        sa.CheckConstraint("dire_networth >= 0"),
        sa.CheckConstraint("radiant_kills IS NULL OR radiant_kills >= 0"),
        sa.CheckConstraint("dire_kills IS NULL OR dire_kills >= 0"),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1"),
        sa.CheckConstraint("acceptance IN ('accepted', 'display_only')"),
        sa.CheckConstraint("frame_sha256 ~ '^[0-9a-f]{64}$'"),
        sa.UniqueConstraint(
            "raybet_match_id",
            "map_number",
            "captured_at",
            name="uq_vision_observations_v2_match_map_time",
        ),
    )
    op.create_index(
        "idx_vision_observations_v2_match_map_time",
        "vision_observations_v2",
        ["raybet_match_id", "map_number", sa.text("captured_at DESC")],
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION dli_reject_vision_observation_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'vision_observations_v2 is append-only';
            END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER vision_observations_v2_append_only
            BEFORE UPDATE OR DELETE ON vision_observations_v2
            FOR EACH ROW
            EXECUTE FUNCTION dli_reject_vision_observation_mutation()
            """
        )
    )


def downgrade() -> None:
    op.drop_table("vision_observations_v2")
    op.execute(sa.text("DROP FUNCTION dli_reject_vision_observation_mutation()"))
