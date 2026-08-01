from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import isfinite
from typing import Protocol

import numpy as np

from app.domain.matches import StoredMatchDetail
from app.domain.streams import StreamCapability
from app.domain.vision import VisionObservation, VisionRecognizedState
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    HealthRepository,
    MatchRepository,
    StreamRepository,
    VisionObservationRepository,
)
from app.infrastructure.database.schema_preflight import run_preflight
from app.infrastructure.raybet import DEFAULT_RAYBET_BASE_URL, RayBetClient
from app.infrastructure.streams import StreamResolutionError, StreamResolver
from app.services.vision_observations import VisionObservationService
from app.settings import SettingsError
from vision import (
    CapturedFrame,
    HLSStreamCapture,
    HudRecognizer,
    VisionConfirmationTracker,
    layout_by_name,
)
from vision.capture import VisionCaptureError
from workers.health import WorkerHealthReporter, WorkerLease

logger = logging.getLogger(__name__)


class MatchReader(Protocol):
    def list_live_ids(self, *, as_of: datetime, limit: int) -> tuple[str, ...]: ...

    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None: ...


class CapabilityResolver(Protocol):
    def resolve(self, match_id: str) -> StreamCapability: ...

    def invalidate(self, match_id: str) -> None: ...


class FrameCapture(Protocol):
    def __enter__(self) -> FrameCapture: ...

    def __exit__(self, *_args: object) -> None: ...

    def read(self, *, timeout_seconds: float) -> CapturedFrame: ...


class FrameRecognizer(Protocol):
    def read(self, image: np.ndarray) -> VisionRecognizedState | None: ...


class ObservationSink(Protocol):
    def observe(
        self,
        match_id: str,
        map_number: int,
        *,
        recognized: VisionRecognizedState | None,
        frame_sha256: str,
        captured_at: datetime,
    ) -> VisionObservation | None: ...


@dataclass(frozen=True, slots=True)
class VisionCycleSummary:
    active_matches: int = 0
    attempted_matches: int = 0
    observations: int = 0
    display_only: int = 0
    accepted: int = 0
    unconfirmed: int = 0
    missing_map: int = 0
    errors: int = 0


def _log(event: str, **fields: object) -> None:
    logger.info(
        json.dumps(
            {"component": "vision_worker", "event": event, **fields},
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def _safe_error_code(error: Exception) -> str:
    if isinstance(error, (VisionCaptureError, StreamResolutionError)):
        return error.error_code
    return f"unexpected_{type(error).__name__}"[:100]


class VisionWorker:
    def __init__(
        self,
        matches: MatchReader,
        resolver: CapabilityResolver,
        recognizer: FrameRecognizer,
        sink: ObservationSink,
        *,
        capture_factory: Callable[[str], FrameCapture] = HLSStreamCapture,
        match_limit: int = 25,
        frames_per_match: int = 2,
        frame_timeout_seconds: float = 20.0,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if match_limit <= 0 or frames_per_match <= 0:
            raise ValueError("Vision limits must be positive")
        if frame_timeout_seconds <= 0:
            raise ValueError("frame_timeout_seconds must be positive")
        self._matches = matches
        self._resolver = resolver
        self._recognizer = recognizer
        self._sink = sink
        self._capture_factory = capture_factory
        self._match_limit = match_limit
        self._frames_per_match = frames_per_match
        self._frame_timeout = frame_timeout_seconds
        self._clock = clock or (lambda: datetime.now(UTC))
        self._trackers: dict[tuple[str, int], VisionConfirmationTracker] = {}

    def collect_once(self) -> VisionCycleSummary:
        as_of = self._clock()
        if as_of.utcoffset() is None:
            raise ValueError("Vision worker clock must be timezone-aware")
        match_ids = self._matches.list_live_ids(
            as_of=as_of.astimezone(UTC), limit=self._match_limit
        )
        attempted = observations = display_only = accepted = 0
        unconfirmed = missing_map = errors = 0
        for match_id in match_ids:
            detail = self._matches.get_detail(match_id, as_of=as_of)
            map_number = detail.current_map if detail is not None else None
            if map_number is None or not 1 <= map_number <= 5:
                missing_map += 1
                _log(
                    "match_skipped",
                    raybet_match_id=match_id,
                    error_code="vision.map_missing",
                    status="degraded",
                )
                continue
            attempted += 1
            try:
                observation = self._observe_match(match_id, map_number)
            except Exception as error:
                errors += 1
                self._resolver.invalidate(match_id)
                _log(
                    "match_failed",
                    raybet_match_id=match_id,
                    map_number=map_number,
                    error_code=_safe_error_code(error),
                    status="error",
                )
                continue
            if observation is None:
                unconfirmed += 1
            else:
                observations += 1
                accepted += int(observation.acceptance == "accepted")
                display_only += int(observation.acceptance == "display_only")
        summary = VisionCycleSummary(
            active_matches=len(match_ids),
            attempted_matches=attempted,
            observations=observations,
            display_only=display_only,
            accepted=accepted,
            unconfirmed=unconfirmed,
            missing_map=missing_map,
            errors=errors,
        )
        _log(
            "cycle_completed",
            **asdict(summary),
            status="degraded" if errors or missing_map else "ok",
        )
        return summary

    def _observe_match(
        self, match_id: str, map_number: int
    ) -> VisionObservation | None:
        capability = self._resolver.resolve(match_id)
        tracker = self._trackers.setdefault(
            (match_id, map_number), VisionConfirmationTracker()
        )
        confirmed: VisionRecognizedState | None = None
        evidence: CapturedFrame | None = None
        with self._capture_factory(capability.url) as capture:
            for _ in range(self._frames_per_match):
                frame = capture.read(timeout_seconds=self._frame_timeout)
                reading = self._recognizer.read(frame.image)
                candidate = tracker.update(reading)
                if candidate is not None:
                    confirmed = candidate
                    evidence = frame
        if confirmed is None or evidence is None:
            return None
        return self._sink.observe(
            match_id,
            map_number,
            recognized=confirmed,
            frame_sha256=evidence.sha256,
            captured_at=evidence.captured_at,
        )


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0 or not isfinite(parsed):
        raise argparse.ArgumentTypeError("value must be a positive finite number")
    return parsed


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return parsed


def parse_args(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> argparse.Namespace:
    source = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Capture and recognize live Dota HUD")
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--interval",
        type=_positive_float,
        default=_positive_float(source.get("VISION_CAPTURE_INTERVAL_SECONDS", "5")),
    )
    parser.add_argument(
        "--frame-timeout",
        type=_positive_float,
        default=_positive_float(source.get("VISION_FRAME_TIMEOUT_SECONDS", "20")),
    )
    parser.add_argument(
        "--frames-per-match",
        type=_positive_int,
        default=_positive_int(source.get("VISION_FRAMES_PER_MATCH", "2")),
    )
    parser.add_argument(
        "--match-limit",
        type=_positive_int,
        default=_positive_int(source.get("VISION_MATCH_LIMIT", "25")),
    )
    parser.add_argument(
        "--layout",
        default=source.get("VISION_LAYOUT", "standard_dota_hud_1080p"),
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=_positive_float(source.get("RAYBET_REQUEST_TIMEOUT_SECONDS", "10")),
    )
    parser.add_argument(
        "--base-url", default=source.get("RAYBET_BASE_URL", DEFAULT_RAYBET_BASE_URL)
    )
    return parser.parse_args(argv)


def run(arguments: argparse.Namespace) -> int:
    try:
        layout = layout_by_name(arguments.layout)
        engine = build_engine()
    except (SettingsError, ValueError):
        _log(
            "startup_failed",
            error_code="vision.configuration_invalid",
            status="error",
        )
        return 2
    lease = WorkerLease.try_acquire(engine, "vision")
    if lease is None:
        _log("startup_failed", error_code="worker.already_running", status="error")
        engine.dispose()
        return 2
    try:
        report = run_preflight(engine)
        if not report.ready:
            _log(
                "startup_failed",
                error_code="database_preflight_failed",
                failed_checks=[
                    check.code for check in report.checks if check.status == "fail"
                ],
                status="error",
            )
            return 2
        factory = create_session_factory(engine)
        health = WorkerHealthReporter(HealthRepository(factory))
        matches = MatchRepository(factory)
        streams = StreamRepository(factory)
        observations = VisionObservationService(VisionObservationRepository(factory))
        with RayBetClient(
            base_url=arguments.base_url, timeout_seconds=arguments.timeout
        ) as client:
            worker = VisionWorker(
                matches,
                StreamResolver(client, streams),
                HudRecognizer(layout),
                observations,
                match_limit=arguments.match_limit,
                frames_per_match=arguments.frames_per_match,
                frame_timeout_seconds=arguments.frame_timeout,
            )
            while True:
                started = time.monotonic()
                summary = worker.collect_once()
                health.record(
                    "vision",
                    degraded=summary.errors > 0,
                    details=asdict(summary),
                )
                if arguments.once:
                    return 1 if summary.errors else 0
                delay = max(0.0, arguments.interval - (time.monotonic() - started))
                time.sleep(delay)
    finally:
        lease.close()
        engine.dispose()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return run(parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
