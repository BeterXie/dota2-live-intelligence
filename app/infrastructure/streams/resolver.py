"""Process-local RayBet stream capability resolution."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import unquote, urlsplit

from app.domain.streams import StreamCapability, StreamStatus
from app.infrastructure.raybet import (
    ExponentialBackoff,
    RayBetClientError,
    RayBetOddsResponse,
)

_ALLOWED_STREAM_HOSTS = frozenset(
    {
        "play.ehome.gg",
        "play.xmshlb.com",
        "qplay.ehome.gg",
        "qplay.shyxswl.com",
    }
)


class StreamClient(Protocol):
    def match_odds(self, match_id: str) -> RayBetOddsResponse: ...


class StreamStatusWriter(Protocol):
    def record(self, status: StreamStatus) -> bool: ...


class StreamResolutionError(RuntimeError):
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


def validate_stream_url(value: object) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise StreamResolutionError("stream_url_invalid")
    if any(character.isspace() or ord(character) < 32 for character in value):
        raise StreamResolutionError("stream_url_invalid")
    if "\\" in value:
        raise StreamResolutionError("stream_url_invalid")
    try:
        parsed = urlsplit(value)
        port = parsed.port
        decoded_path = unquote(parsed.path, errors="strict")
    except (UnicodeError, ValueError) as error:
        raise StreamResolutionError("stream_url_invalid") from error
    hostname = parsed.hostname.casefold() if parsed.hostname is not None else None
    if (
        parsed.scheme.casefold() != "https"
        or hostname not in _ALLOWED_STREAM_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or parsed.fragment
        or not parsed.path.startswith("/")
        or not decoded_path.casefold().endswith(".m3u8")
        or any(segment in {".", ".."} for segment in decoded_path.split("/"))
        or any(character in decoded_path for character in ("?", "#", "\x00", "\\"))
    ):
        raise StreamResolutionError("stream_url_invalid")
    return value


class StreamResolver:
    def __init__(
        self,
        client: StreamClient,
        status_writer: StreamStatusWriter,
        *,
        capability_ttl_seconds: float = 30.0,
        clock: Callable[[], datetime] | None = None,
        backoff: ExponentialBackoff | None = None,
    ) -> None:
        if capability_ttl_seconds <= 0:
            raise ValueError("capability_ttl_seconds must be positive")
        self._client = client
        self._status_writer = status_writer
        self._ttl = timedelta(seconds=capability_ttl_seconds)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._backoff = backoff or ExponentialBackoff()
        self._cache: dict[str, StreamCapability] = {}

    def resolve(self, match_id: str) -> StreamCapability:
        if not match_id.isdigit():
            raise StreamResolutionError("stream_match_id_invalid")
        now = self._now()
        cached = self._cache.get(match_id)
        if cached is not None and now < cached.expires_at:
            return cached
        request_key = f"stream:{match_id}"
        if self._backoff.blocked(request_key):
            raise StreamResolutionError("stream_refresh_backoff")
        try:
            response = self._client.match_odds(match_id)
        except RayBetClientError as error:
            self._backoff.record_failure(request_key, error)
            self._record_failure(match_id, now, "stream_refresh_failed")
            raise StreamResolutionError("stream_refresh_failed") from error
        try:
            url = validate_stream_url(
                response.result.get("live_url")
                if response.result is not None
                else None
            )
        except StreamResolutionError as error:
            self._record_failure(match_id, response.received_at, error.error_code)
            raise
        capability = StreamCapability(
            raybet_match_id=match_id,
            url=url,
            resolved_at=response.received_at,
            expires_at=response.received_at + self._ttl,
        )
        self._status_writer.record(
            StreamStatus(
                raybet_match_id=match_id,
                available=True,
                source="raybet",
                observed_at=response.received_at,
            )
        )
        self._cache[match_id] = capability
        self._backoff.record_success(request_key)
        return capability

    def invalidate(self, match_id: str) -> None:
        self._cache.pop(match_id, None)

    def _record_failure(
        self, match_id: str, observed_at: datetime, error_code: str
    ) -> None:
        self._status_writer.record(
            StreamStatus(
                raybet_match_id=match_id,
                available=False,
                source="raybet",
                error_code=error_code,
                observed_at=observed_at,
            )
        )

    def _now(self) -> datetime:
        value = self._clock()
        if value.utcoffset() is None:
            raise ValueError("stream resolver clock must be timezone-aware")
        return value.astimezone(UTC)
