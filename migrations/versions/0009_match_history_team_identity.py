"""Add causal match history and explicit provider team identities.

Revision ID: 0009_match_history_team_identity
Revises: 0008_worker_health_v2
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_match_history_team_identity"
down_revision: str | None = "0008_worker_health_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "team_identity_mappings_v2",
        sa.Column("mapping_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("canonical_team_id", sa.BigInteger(), nullable=False),
        sa.Column("raybet_team_id", sa.BigInteger()),
        sa.Column("opendota_team_id", sa.BigInteger()),
        sa.Column("stratz_team_id", sa.BigInteger()),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("canonical_team_id > 0"),
        sa.CheckConstraint("raybet_team_id IS NULL OR raybet_team_id > 0"),
        sa.CheckConstraint("opendota_team_id IS NULL OR opendota_team_id > 0"),
        sa.CheckConstraint("stratz_team_id IS NULL OR stratz_team_id > 0"),
        sa.CheckConstraint(
            "raybet_team_id IS NOT NULL OR opendota_team_id IS NOT NULL "
            "OR stratz_team_id IS NOT NULL"
        ),
        sa.CheckConstraint("source <> ''"),
        sa.CheckConstraint("created_by <> ''"),
    )
    op.create_index(
        "idx_team_identity_v2_raybet_time",
        "team_identity_mappings_v2",
        ["raybet_team_id", sa.text("observed_at DESC"), sa.text("mapping_id DESC")],
        postgresql_where=sa.text("raybet_team_id IS NOT NULL"),
    )
    op.create_index(
        "idx_team_identity_v2_canonical_time",
        "team_identity_mappings_v2",
        [
            "canonical_team_id",
            sa.text("observed_at DESC"),
            sa.text("mapping_id DESC"),
        ],
    )
    op.create_index(
        "idx_team_identity_v2_opendota_time",
        "team_identity_mappings_v2",
        ["opendota_team_id", sa.text("observed_at DESC")],
        postgresql_where=sa.text("opendota_team_id IS NOT NULL"),
    )
    op.create_index(
        "idx_team_identity_v2_stratz_time",
        "team_identity_mappings_v2",
        ["stratz_team_id", sa.text("observed_at DESC")],
        postgresql_where=sa.text("stratz_team_id IS NOT NULL"),
    )

    op.create_table(
        "match_state_snapshots_v2",
        sa.Column("snapshot_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("raybet_match_id", sa.Text(), nullable=False),
        sa.Column("phase", sa.Text(), nullable=False),
        sa.Column("raybet_match_type", sa.Integer(), nullable=False),
        sa.Column("tournament", sa.Text()),
        sa.Column("team_one_name", sa.Text(), nullable=False),
        sa.Column("team_two_name", sa.Text(), nullable=False),
        sa.Column("raybet_team_one_id", sa.BigInteger()),
        sa.Column("raybet_team_two_id", sa.BigInteger()),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("best_of", sa.Integer()),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("current_map", sa.Integer()),
        sa.Column("state_hash", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "raybet_match_id",
            "observed_at",
            name="uq_match_state_snapshots_v2_observation",
        ),
        sa.CheckConstraint("raybet_match_id <> ''"),
        sa.CheckConstraint("phase IN ('prematch', 'live')"),
        sa.CheckConstraint("raybet_match_type IN (1, 2, 3)"),
        sa.CheckConstraint("team_one_name <> '' AND team_two_name <> ''"),
        sa.CheckConstraint("team_one_name <> team_two_name"),
        sa.CheckConstraint(
            "raybet_team_one_id IS NULL OR raybet_team_one_id > 0"
        ),
        sa.CheckConstraint(
            "raybet_team_two_id IS NULL OR raybet_team_two_id > 0"
        ),
        sa.CheckConstraint(
            "raybet_team_one_id IS NULL OR raybet_team_two_id IS NULL "
            "OR raybet_team_one_id <> raybet_team_two_id"
        ),
        sa.CheckConstraint("best_of IS NULL OR best_of BETWEEN 1 AND 10"),
        sa.CheckConstraint("current_map IS NULL OR current_map BETWEEN 1 AND 10"),
        sa.CheckConstraint("status <> ''"),
        sa.CheckConstraint("state_hash <> ''"),
    )
    op.create_index(
        "idx_match_state_snapshots_v2_latest",
        "match_state_snapshots_v2",
        ["raybet_match_id", sa.text("observed_at DESC"), sa.text("snapshot_id DESC")],
    )
    op.create_index(
        "idx_match_state_snapshots_v2_phase_status_time",
        "match_state_snapshots_v2",
        ["phase", "status", sa.text("observed_at DESC")],
    )
    op.execute(
        sa.text(
            """
            INSERT INTO match_state_snapshots_v2 (
                raybet_match_id, phase, raybet_match_type, tournament,
                team_one_name, team_two_name, scheduled_at, best_of, status,
                current_map, state_hash, observed_at
            )
            SELECT
                raybet_match_id,
                CASE WHEN lower(status) IN ('1', 'prematch', 'upcoming', 'scheduled')
                     THEN 'prematch' ELSE 'live' END,
                CASE WHEN lower(status) IN ('1', 'prematch', 'upcoming', 'scheduled')
                     THEN 3 ELSE 1 END,
                tournament,
                team_one,
                team_two,
                live_text_timestamp_utc(scheduled_at),
                best_of,
                status,
                NULL,
                'legacy:' || md5(raybet_match_id || ':' || updated_at),
                live_text_timestamp_utc(updated_at)
            FROM raybet_matches
            WHERE live_text_timestamp_utc(updated_at) IS NOT NULL
              AND team_one IS NOT NULL AND team_one <> ''
              AND team_two IS NOT NULL AND team_two <> ''
              AND team_one <> team_two
              AND status IS NOT NULL AND status <> ''
            ON CONFLICT (raybet_match_id, observed_at) DO NOTHING
            """
        )
    )

    for table in ("team_identity_mappings_v2", "match_state_snapshots_v2"):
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
    for table in ("match_state_snapshots_v2", "team_identity_mappings_v2"):
        op.drop_table(table)
        op.execute(sa.text(f"DROP FUNCTION dli_reject_{table}_mutation()"))
