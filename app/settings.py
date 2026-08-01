"""Runtime configuration loaded directly from the process environment."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

DATABASE_URL_ENV = "DATABASE_URL"
REQUIRED_DRIVER = "postgresql+psycopg"


class SettingsError(ValueError):
    """Raised when runtime configuration is missing or unsafe."""


def require_database_url(
    value: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> URL:
    """Return the sole database authority and reject every non-psycopg backend."""

    source = os.environ if environ is None else environ
    configured = value if value is not None else source.get(DATABASE_URL_ENV)
    if configured is None or not configured.strip():
        raise SettingsError(f"{DATABASE_URL_ENV} is required")
    try:
        url = make_url(configured.strip())
    except ArgumentError as error:
        raise SettingsError(
            f"{DATABASE_URL_ENV} is not a valid SQLAlchemy URL"
        ) from error
    if url.drivername != REQUIRED_DRIVER:
        raise SettingsError(
            f"{DATABASE_URL_ENV} must use {REQUIRED_DRIVER}; received {url.drivername}"
        )
    if not url.database:
        raise SettingsError(f"{DATABASE_URL_ENV} must name a PostgreSQL database")
    return url


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: URL

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> Settings:
        return cls(database_url=require_database_url(environ=environ))
