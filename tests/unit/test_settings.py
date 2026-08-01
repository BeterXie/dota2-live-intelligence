from __future__ import annotations

import pytest

from app.settings import SettingsError, require_database_url


def test_database_url_accepts_only_explicit_psycopg_driver() -> None:
    url = require_database_url(
        environ={
            "DATABASE_URL": "postgresql+psycopg://user:secret@localhost:5432/dli"
        }
    )

    assert url.drivername == "postgresql+psycopg"
    assert url.database == "dli"


@pytest.mark.parametrize(
    "configured",
    [
        "",
        "postgresql://user:secret@localhost/dli",
        "postgresql+psycopg2://user:secret@localhost/dli",
        "sqlite:///runtime.db",
    ],
)
def test_database_url_rejects_missing_or_non_psycopg_values(configured: str) -> None:
    with pytest.raises(SettingsError):
        require_database_url(environ={"DATABASE_URL": configured})


def test_database_url_does_not_consult_secondary_environment_names() -> None:
    with pytest.raises(SettingsError, match="DATABASE_URL is required"):
        require_database_url(environ={"DB_URL": "postgresql+psycopg://host/db"})
