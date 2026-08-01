"""Add mutable worker heartbeat projection.

Revision ID: 0008_worker_health_v2
Revises: 0007_postmatch_evaluations_v2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_worker_health_v2"
down_revision: str | None = "0007_postmatch_evaluations_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "worker_health_v2",
        sa.Column("component", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.Text()),
        sa.Column(
            "details_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.CheckConstraint("status IN ('ok', 'degraded', 'error')"),
    )


def downgrade() -> None:
    op.drop_table("worker_health_v2")
