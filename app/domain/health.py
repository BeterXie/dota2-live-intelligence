from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    component: str
    status: Literal["ok", "degraded", "error"]
    heartbeat_at: datetime
    last_success_at: datetime | None
    last_error_at: datetime | None
    error_code: str | None
    details: tuple[tuple[str, int | float | str | bool], ...]
