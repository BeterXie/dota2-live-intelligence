from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from app.domain.vision import VisionObservation, VisionRecognizedState
from app.services.vision_observations import VisionObservationService

NOW = datetime(2026, 8, 1, 14, tzinfo=UTC)


class Repository:
    def __init__(self) -> None:
        self.values: list[VisionObservation] = []

    def record(self, observation: VisionObservation) -> VisionObservation:
        saved = replace(observation, observation_id=len(self.values) + 1)
        self.values.append(saved)
        return saved


def recognized(confidence: float) -> VisionRecognizedState:
    return VisionRecognizedState(600, 20_000, 18_500, 10, 7, False, confidence)


def test_confidence_boundary_separates_accepted_and_display_only() -> None:
    repository = Repository()
    service = VisionObservationService(repository)

    accepted = service.observe(
        "match-1",
        1,
        recognized=recognized(0.9),
        frame_sha256="a" * 64,
        captured_at=NOW,
    )
    display_only = service.observe(
        "match-1",
        1,
        recognized=recognized(0.89),
        frame_sha256="b" * 64,
        captured_at=NOW.replace(second=1),
    )

    assert accepted is not None and accepted.acceptance == "accepted"
    assert display_only is not None and display_only.acceptance == "display_only"


def test_unreadable_frame_does_not_create_zero_observation() -> None:
    repository = Repository()
    service = VisionObservationService(repository)

    result = service.observe(
        "match-1",
        1,
        recognized=None,
        frame_sha256="a" * 64,
        captured_at=NOW,
    )

    assert result is None
    assert repository.values == []


def test_bucketed_economy_is_diagnostic_only_without_invented_totals() -> None:
    repository = Repository()
    service = VisionObservationService(repository)
    bucket = VisionRecognizedState(
        600,
        None,
        None,
        10,
        7,
        None,
        0.95,
        "radiant",
        11_000,
        11_999,
    )

    saved = service.observe(
        "match-1",
        1,
        recognized=bucket,
        frame_sha256="c" * 64,
        captured_at=NOW,
    )

    assert saved is not None and saved.acceptance == "display_only"
    assert saved.state.radiant_networth is None
    assert saved.state.dire_networth is None
