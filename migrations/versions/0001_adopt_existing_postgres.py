"""Adopt the existing PostgreSQL schema without rewriting legacy history.

Revision ID: 0001_adopt_existing_postgres
Revises:
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from app.infrastructure.database.schema_preflight import assert_adoptable_schema

revision: str = "0001_adopt_existing_postgres"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    assert_adoptable_schema(op.get_bind())


def downgrade() -> None:
    # Adoption owns no legacy object and therefore has nothing destructive to undo.
    pass
