from __future__ import annotations

from typing import Protocol

from app.domain.health import ComponentHealth


class HealthStore(Protocol):
    def list(self) -> tuple[ComponentHealth, ...]: ...


class HealthService:
    def __init__(self, repository: HealthStore) -> None:
        self._repository = repository

    def components(self) -> tuple[ComponentHealth, ...]:
        return self._repository.list()
