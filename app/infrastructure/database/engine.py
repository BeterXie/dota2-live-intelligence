"""Construction of the PostgreSQL-only SQLAlchemy engine."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine

from app.settings import require_database_url


def build_engine(database_url: str | URL | None = None) -> Engine:
    """Create an engine without reading configuration from any secondary source."""

    if isinstance(database_url, URL):
        if database_url.drivername != "postgresql+psycopg" or not database_url.database:
            raise ValueError(
                "database URL must use postgresql+psycopg and name a database"
            )
        url = database_url
    else:
        url = require_database_url(database_url)
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        hide_parameters=True,
    )
