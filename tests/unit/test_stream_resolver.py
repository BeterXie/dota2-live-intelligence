from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.streams import StreamStatus
from app.infrastructure.raybet import RayBetClientError, RayBetOddsResponse
from app.infrastructure.streams import (
    StreamResolutionError,
    StreamResolver,
    validate_stream_url,
)

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)
SIGNED_URL = (
    "https://qplay.ehome.gg/live/42.m3u8?auth_key=EPHEMERAL_SECRET_MARKER"
)


class Writer:
    def __init__(self) -> None:
        self.statuses: list[StreamStatus] = []

    def record(self, status: StreamStatus) -> bool:
        self.statuses.append(status)
        return True


class Client:
    def __init__(self, clock: list[datetime]) -> None:
        self.clock = clock
        self.calls = 0

    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        self.calls += 1
        return RayBetOddsResponse(
            {"id": match_id, "game_id": 151, "live_url": SIGNED_URL},
            self.clock[0],
        )


def test_resolver_keeps_signed_capability_only_in_instance_cache() -> None:
    clock = [NOW]
    writer = Writer()
    client = Client(clock)
    resolver = StreamResolver(
        client,
        writer,
        capability_ttl_seconds=30,
        clock=lambda: clock[0],
    )

    first = resolver.resolve("42")
    second = resolver.resolve("42")

    assert first is second
    assert first.url == SIGNED_URL
    assert client.calls == 1
    assert writer.statuses == [
        StreamStatus("42", True, "raybet", NOW)
    ]
    assert "EPHEMERAL_SECRET_MARKER" not in repr(first)


def test_expired_capability_is_refreshed() -> None:
    clock = [NOW]
    client = Client(clock)
    resolver = StreamResolver(
        client,
        Writer(),
        capability_ttl_seconds=30,
        clock=lambda: clock[0],
    )
    resolver.resolve("42")
    clock[0] += timedelta(seconds=31)

    refreshed = resolver.resolve("42")

    assert client.calls == 2
    assert refreshed.resolved_at == clock[0]


class FailingClient:
    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        raise RayBetClientError("raybet_transport_error", retryable=True)


class UnavailableClient:
    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        return RayBetOddsResponse(None, NOW)


def test_transport_failure_records_only_safe_status() -> None:
    writer = Writer()
    resolver = StreamResolver(FailingClient(), writer, clock=lambda: NOW)

    with pytest.raises(StreamResolutionError) as raised:
        resolver.resolve("42")

    assert raised.value.error_code == "stream_refresh_failed"
    assert writer.statuses == [
        StreamStatus(
            "42",
            False,
            "raybet",
            NOW,
            error_code="stream_refresh_failed",
        )
    ]
    assert "EPHEMERAL" not in str(raised.value)


def test_unavailable_odds_result_records_stream_as_unavailable() -> None:
    writer = Writer()
    resolver = StreamResolver(UnavailableClient(), writer, clock=lambda: NOW)

    with pytest.raises(StreamResolutionError) as raised:
        resolver.resolve("42")

    assert raised.value.error_code == "stream_url_invalid"
    assert writer.statuses == [
        StreamStatus("42", False, "raybet", NOW, error_code="stream_url_invalid")
    ]


@pytest.mark.parametrize(
    "url",
    (
        "http://qplay.ehome.gg/live.m3u8",
        "https://localhost/live.m3u8",
        "https://user:pass@qplay.ehome.gg/live.m3u8",
        "https://qplay.ehome.gg:8443/live.m3u8",
        "https://qplay.ehome.gg/../live.m3u8",
        "https://qplay.ehome.gg/live.m3u8#fragment",
    ),
)
def test_stream_url_validation_fails_closed(url: str) -> None:
    with pytest.raises(StreamResolutionError, match="stream_url_invalid"):
        validate_stream_url(url)


def test_signed_allowlisted_stream_url_is_accepted_without_modification() -> None:
    assert validate_stream_url(SIGNED_URL) == SIGNED_URL
