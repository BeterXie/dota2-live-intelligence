from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import text

from app.domain.health import ComponentHealth
from app.infrastructure.database.repositories._mapping import (
    optional_utc_datetime,
    utc_datetime,
)
from app.infrastructure.database.session import SessionFactory, session_scope


class HealthRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def record(
        self,
        component: str,
        *,
        status: Literal["ok", "degraded", "error"],
        heartbeat_at: datetime,
        error_code: str | None = None,
        details: Mapping[str, int | float | str | bool] | None = None,
    ) -> None:
        if not component or heartbeat_at.utcoffset() is None:
            raise ValueError("health.boundary_invalid")
        with session_scope(self._session_factory) as session:
            session.execute(
                text("""
                INSERT INTO worker_health_v2 (
                    component, status, heartbeat_at, last_success_at,
                    last_error_at, error_code, details_json
                ) VALUES (
                    :component, :status, :heartbeat_at,
                    CASE WHEN :status='ok' THEN :heartbeat_at END,
                    CASE WHEN :status<>'ok' THEN :heartbeat_at END,
                    :error_code, CAST(:details AS jsonb)
                )
                ON CONFLICT (component) DO UPDATE SET
                    status=EXCLUDED.status,
                    heartbeat_at=EXCLUDED.heartbeat_at,
                    last_success_at=CASE WHEN EXCLUDED.status='ok'
                        THEN EXCLUDED.heartbeat_at
                        ELSE worker_health_v2.last_success_at END,
                    last_error_at=CASE WHEN EXCLUDED.status<>'ok'
                        THEN EXCLUDED.heartbeat_at
                        ELSE worker_health_v2.last_error_at END,
                    error_code=EXCLUDED.error_code,
                    details_json=EXCLUDED.details_json
            """),
                {
                    "component": component,
                    "status": status,
                    "heartbeat_at": heartbeat_at,
                    "error_code": error_code,
                    "details": json.dumps(
                        details or {}, sort_keys=True, separators=(",", ":")
                    ),
                },
            )

    def list(self) -> tuple[ComponentHealth, ...]:
        with self._session_factory() as session:
            rows = session.execute(
                text("SELECT * FROM worker_health_v2 ORDER BY component")
            ).mappings()
            return tuple(_component(cast(Mapping[str, object], row)) for row in rows)


def _component(row: Mapping[str, object]) -> ComponentHealth:
    status = str(row["status"])
    if status not in {"ok", "degraded", "error"}:
        raise ValueError("health.stored_status_invalid")
    details = row["details_json"]
    return ComponentHealth(
        str(row["component"]),
        cast(Literal["ok", "degraded", "error"], status),
        utc_datetime(row["heartbeat_at"], column="heartbeat_at"),
        optional_utc_datetime(row["last_success_at"], column="last_success_at"),
        optional_utc_datetime(row["last_error_at"], column="last_error_at"),
        str(row["error_code"]) if row["error_code"] is not None else None,
        tuple(sorted((str(key), value) for key, value in details.items()))
        if isinstance(details, dict)
        else (),
    )
