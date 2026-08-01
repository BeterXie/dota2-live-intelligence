"""Add safe append-only stream availability observations.

Revision ID: 0002_stream_observations_v2
Revises: 0001_adopt_existing_postgres
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_stream_observations_v2"
down_revision: str | None = "0001_adopt_existing_postgres"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stream_observations_v2",
        sa.Column(
            "observation_id",
            sa.BigInteger(),
            sa.Identity(),
            primary_key=True,
        ),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("available", sa.SmallInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text()),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("available IN (0, 1)"),
        sa.CheckConstraint("source = 'raybet'"),
        sa.CheckConstraint(
            "(available = 1 AND error_code IS NULL) "
            "OR (available = 0 AND length(trim(error_code)) > 0)"
        ),
        sa.UniqueConstraint(
            "raybet_match_id",
            "observed_at",
            name="uq_stream_observations_v2_match_time",
        ),
    )
    op.create_index(
        "idx_stream_observations_v2_match_time",
        "stream_observations_v2",
        ["raybet_match_id", sa.text("observed_at DESC")],
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION dli_reject_stream_observation_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'stream_observations_v2 is append-only';
            END;
            $$ LANGUAGE plpgsql
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER stream_observations_v2_append_only
            BEFORE UPDATE OR DELETE ON stream_observations_v2
            FOR EACH ROW
            EXECUTE FUNCTION dli_reject_stream_observation_mutation()
            """
        )
    )


def downgrade() -> None:
    op.drop_table("stream_observations_v2")
    op.execute(
        sa.text("DROP FUNCTION dli_reject_stream_observation_mutation()")
    )
