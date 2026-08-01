from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal, Protocol

from app.domain.vision import VisionObservation, VisionRecognizedState


class VisionObservationStore(Protocol):
    def record(self, observation: VisionObservation) -> VisionObservation: ...


class VisionObservationService:
    def __init__(
        self,
        repository: VisionObservationStore,
        *,
        accepted_confidence: float = 0.9,
    ) -> None:
        if not 0 < accepted_confidence <= 1:
            raise ValueError("vision.accepted_confidence_invalid")
        self._repository = repository
        self._accepted_confidence = accepted_confidence

    def observe(
        self,
        match_id: str,
        map_number: int,
        *,
        recognized: VisionRecognizedState | None,
        frame_sha256: str,
        captured_at: datetime,
    ) -> VisionObservation | None:
        if recognized is None:
            return None
        if captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        acceptance: Literal["accepted", "display_only"] = (
            "accepted"
            if recognized.has_exact_networth
            and recognized.confidence >= self._accepted_confidence
            else "display_only"
        )
        observation = VisionObservation(
            observation_id=None,
            raybet_match_id=match_id,
            map_number=map_number,
            state=recognized,
            acceptance=acceptance,
            frame_sha256=frame_sha256,
            captured_at=captured_at.astimezone(UTC),
        )
        return self._repository.record(observation)
