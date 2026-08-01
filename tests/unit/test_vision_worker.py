from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.streams import StreamCapability
from app.domain.vision import VisionObservation, VisionRecognizedState
from app.services.vision_observations import VisionObservationService
from vision.capture import CapturedFrame, VisionCaptureError, frame_sha256
from workers.vision import VisionWorker, parse_args

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)
IMAGE = np.full((20, 30, 3), 100, dtype=np.uint8)
SIGNED_URL = "https://play.ehome.gg/live.m3u8?sig=redacted-example"


class Matches:
    def __init__(
        self, match_ids: tuple[str, ...], *, missing_map: set[str] | None = None
    ):
        self.match_ids = match_ids
        self.missing_map = missing_map or set()

    def list_live_ids(self, *, as_of: datetime, limit: int) -> tuple[str, ...]:
        return self.match_ids[:limit]

    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail | None:
        return StoredMatchDetail(
            MatchSummary(match_id, None, "A", "B", None, 3, "live", NOW),
            None if match_id in self.missing_map else 1,
        )


class Resolver:
    def __init__(self) -> None:
        self.invalidated: list[str] = []

    def resolve(self, match_id: str) -> StreamCapability:
        return StreamCapability(
            match_id,
            SIGNED_URL,
            NOW,
            NOW + timedelta(seconds=30),
        )

    def invalidate(self, match_id: str) -> None:
        self.invalidated.append(match_id)


class Capture:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.sequence = 0

    def __enter__(self) -> Capture:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, *, timeout_seconds: float) -> CapturedFrame:
        if self.fail:
            raise VisionCaptureError("vision.frame_timeout")
        self.sequence += 1
        return CapturedFrame(
            IMAGE,
            NOW + timedelta(seconds=self.sequence),
            self.sequence,
            frame_sha256(IMAGE),
        )


class Recognizer:
    def __init__(self) -> None:
        self.calls = 0

    def read(self, image: np.ndarray) -> VisionRecognizedState:
        self.calls += 1
        return VisionRecognizedState(
            100 + self.calls,
            None,
            None,
            12,
            3,
            None,
            0.95,
            "radiant",
            11_000,
            11_999,
        )


class Repository:
    def __init__(self) -> None:
        self.values: list[VisionObservation] = []

    def record(self, observation: VisionObservation) -> VisionObservation:
        saved = replace(observation, observation_id=len(self.values) + 1)
        self.values.append(saved)
        return saved


def test_worker_persists_confirmed_display_only_bucket_and_skips_missing_map(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repository = Repository()
    resolver = Resolver()
    seen_urls: list[str] = []

    def capture_factory(url: str) -> Capture:
        seen_urls.append(url)
        return Capture()

    caplog.set_level(logging.INFO)
    summary = VisionWorker(
        Matches(("42", "43"), missing_map={"43"}),
        resolver,
        Recognizer(),
        VisionObservationService(repository),
        capture_factory=capture_factory,
        clock=lambda: NOW,
    ).collect_once()

    assert summary.observations == 1 and summary.display_only == 1
    assert summary.missing_map == 1 and summary.errors == 0
    assert seen_urls == [SIGNED_URL]
    assert repository.values[0].state.radiant_networth is None
    assert repository.values[0].frame_sha256 == frame_sha256(IMAGE)
    assert SIGNED_URL not in caplog.text


def test_one_match_capture_failure_does_not_block_another_match(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repository = Repository()
    resolver = Resolver()
    calls = 0

    def capture_factory(url: str) -> Capture:
        nonlocal calls
        calls += 1
        return Capture(fail=calls == 1)

    caplog.set_level(logging.INFO)
    summary = VisionWorker(
        Matches(("41", "42")),
        resolver,
        Recognizer(),
        VisionObservationService(repository),
        capture_factory=capture_factory,
        clock=lambda: NOW,
    ).collect_once()

    assert summary.errors == 1 and summary.observations == 1
    assert resolver.invalidated == ["41"]
    assert len(repository.values) == 1
    assert "vision.frame_timeout" in caplog.text
    assert SIGNED_URL not in caplog.text


def test_vision_cli_has_safe_once_and_explicit_polling_defaults() -> None:
    arguments = parse_args(
        ["--once"],
        environ={
            "VISION_CAPTURE_INTERVAL_SECONDS": "6",
            "VISION_FRAME_TIMEOUT_SECONDS": "15",
            "VISION_FRAMES_PER_MATCH": "2",
            "VISION_MATCH_LIMIT": "10",
        },
    )

    assert arguments.once
    assert arguments.interval == 6
    assert arguments.frame_timeout == 15
    assert arguments.frames_per_match == 2
    assert arguments.match_limit == 10
