"""Small in-memory backoff boundary for independent RayBet requests."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from app.infrastructure.raybet.client import RayBetClientError


@dataclass(frozen=True, slots=True)
class _BackoffState:
    failures: int
    retry_at: float


class ExponentialBackoff:
    def __init__(
        self,
        *,
        initial_seconds: float = 3.0,
        maximum_seconds: float = 300.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if initial_seconds <= 0 or maximum_seconds < initial_seconds:
            raise ValueError("invalid backoff bounds")
        self._initial_seconds = initial_seconds
        self._maximum_seconds = maximum_seconds
        self._clock = clock or time.monotonic
        self._states: dict[str, _BackoffState] = {}

    def blocked(self, key: str) -> bool:
        state = self._states.get(key)
        return state is not None and self._clock() < state.retry_at

    def record_success(self, key: str) -> None:
        self._states.pop(key, None)

    def record_failure(self, key: str, error: Exception) -> bool:
        retryable = (
            isinstance(error, RayBetClientError) and error.retryable
        ) or isinstance(error, (ConnectionError, TimeoutError))
        if not retryable:
            self._states.pop(key, None)
            return False
        previous = self._states.get(key)
        failures = 1 if previous is None else previous.failures + 1
        delay = min(
            self._maximum_seconds,
            self._initial_seconds * (2 ** min(failures - 1, 16)),
        )
        self._states[key] = _BackoffState(failures, self._clock() + delay)
        return True

    def retry_in_seconds(self, key: str) -> float:
        state = self._states.get(key)
        if state is None:
            return 0.0
        return max(0.0, state.retry_at - self._clock())
