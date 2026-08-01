from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.infrastructure.database.repositories import HealthRepository


class WorkerLease:
    def __init__(self, connection: Connection, component: str) -> None:
        self._connection = connection
        self._component = component
        self._closed = False

    @classmethod
    def try_acquire(cls, engine: Engine, component: str) -> WorkerLease | None:
        connection = engine.connect()
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(hashtextextended(:component, 0))"),
                {"component": component},
            ).scalar_one()
        )
        if not acquired:
            connection.close()
            return None
        return cls(connection, component)

    def close(self) -> None:
        if self._closed:
            return
        try:
            self._connection.execute(
                text("SELECT pg_advisory_unlock(hashtextextended(:component, 0))"),
                {"component": self._component},
            )
        finally:
            self._closed = True
            self._connection.close()


class WorkerHealthReporter:
    def __init__(self, repository: HealthRepository) -> None:
        self._repository = repository

    def record(
        self,
        component: str,
        *,
        degraded: bool,
        details: Mapping[str, int | float | str | bool],
    ) -> None:
        self._repository.record(
            component,
            status="degraded" if degraded else "ok",
            heartbeat_at=datetime.now(UTC),
            error_code=f"{component}.cycle_degraded" if degraded else None,
            details=details,
        )
