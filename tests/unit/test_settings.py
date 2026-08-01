from __future__ import annotations

import pytest

from app.settings import Settings, SettingsError, require_database_url


def test_database_url_accepts_only_explicit_psycopg_driver() -> None:
    url = require_database_url(
        environ={"DATABASE_URL": "postgresql+psycopg://user:secret@localhost:5432/dli"}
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


def test_stratz_settings_are_optional_but_strict_when_present() -> None:
    settings = Settings.from_environment(
        {
            "DATABASE_URL": "postgresql+psycopg://user:secret@localhost/dli",
            "STRATZ_API_TOKEN": "  private-token  ",
            "STRATZ_REQUEST_TIMEOUT_SECONDS": "12.5",
        }
    )

    assert settings.stratz_api_token == "private-token"
    assert settings.stratz_request_timeout_seconds == 12.5
    assert "private-token" not in str(settings.database_url)
    assert "private-token" not in repr(settings)


@pytest.mark.parametrize("timeout", ["", "zero", "0", "-1", "nan", "inf"])
def test_stratz_timeout_rejects_invalid_values(timeout: str) -> None:
    with pytest.raises(SettingsError, match="STRATZ_REQUEST_TIMEOUT_SECONDS"):
        Settings.from_environment(
            {
                "DATABASE_URL": "postgresql+psycopg://localhost/dli",
                "STRATZ_REQUEST_TIMEOUT_SECONDS": timeout,
            }
        )
