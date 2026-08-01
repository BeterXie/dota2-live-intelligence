from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class StreamStatus:
    raybet_match_id: str
    available: bool
    source: str
    observed_at: datetime
    error_code: str | None = None

    def __post_init__(self) -> None:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if self.source != "raybet":
            raise ValueError("stream status source must be raybet")
        if self.available == (self.error_code is not None):
            raise ValueError("stream status availability and error code conflict")


@dataclass(frozen=True, slots=True, repr=False)
class StreamCapability:
    raybet_match_id: str
    url: str = field(repr=False)
    resolved_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        if self.resolved_at.utcoffset() is None or self.expires_at.utcoffset() is None:
            raise ValueError("stream capability timestamps must be timezone-aware")
        if self.expires_at <= self.resolved_at:
            raise ValueError("stream capability must expire after resolution")

    def __repr__(self) -> str:
        return (
            "StreamCapability("
            f"raybet_match_id={self.raybet_match_id!r}, "
            f"resolved_at={self.resolved_at!r}, expires_at={self.expires_at!r})"
        )
