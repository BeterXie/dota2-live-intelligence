from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from app.infrastructure.database.repositories import HealthRepository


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
