"""Represent exact or bucketed Vision economy without fabrication.

Revision ID: 0005_vision_economy_evidence
Revises: 0004_rosh_analyses_v2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_vision_economy_evidence"
down_revision: str | None = "0004_rosh_analyses_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("vision_observations_v2", "radiant_networth", nullable=True)
    op.alter_column("vision_observations_v2", "dire_networth", nullable=True)
    op.add_column(
        "vision_observations_v2", sa.Column("networth_advantage_side", sa.Text())
    )
    op.add_column(
        "vision_observations_v2", sa.Column("networth_advantage_min", sa.BigInteger())
    )
    op.add_column(
        "vision_observations_v2", sa.Column("networth_advantage_max", sa.BigInteger())
    )
    op.create_check_constraint(
        "ck_vision_observations_v2_economy_evidence",
        "vision_observations_v2",
        """
        (
            radiant_networth IS NOT NULL
            AND dire_networth IS NOT NULL
            AND networth_advantage_side IS NULL
            AND networth_advantage_min IS NULL
            AND networth_advantage_max IS NULL
        ) OR (
            radiant_networth IS NULL
            AND dire_networth IS NULL
            AND networth_advantage_side IN ('radiant', 'dire')
            AND networth_advantage_min >= 0
            AND networth_advantage_max >= networth_advantage_min
        )
        """,
    )
    op.create_check_constraint(
        "ck_vision_observations_v2_acceptance_exact",
        "vision_observations_v2",
        "acceptance <> 'accepted' OR "
        "(radiant_networth IS NOT NULL AND dire_networth IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_vision_observations_v2_acceptance_exact",
        "vision_observations_v2",
        type_="check",
    )
    op.drop_constraint(
        "ck_vision_observations_v2_economy_evidence",
        "vision_observations_v2",
        type_="check",
    )
    op.drop_column("vision_observations_v2", "networth_advantage_max")
    op.drop_column("vision_observations_v2", "networth_advantage_min")
    op.drop_column("vision_observations_v2", "networth_advantage_side")
    op.alter_column("vision_observations_v2", "dire_networth", nullable=False)
    op.alter_column("vision_observations_v2", "radiant_networth", nullable=False)
