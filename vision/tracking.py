from __future__ import annotations

from collections import deque

from app.domain.vision import VisionRecognizedState


class VisionConfirmationTracker:
    def __init__(self, confirmations: int = 2, min_confidence: float = 0.55) -> None:
        if confirmations <= 0:
            raise ValueError("confirmations must be positive")
        if not 0 <= min_confidence <= 1:
            raise ValueError("min_confidence must be between zero and one")
        self._recent: deque[VisionRecognizedState] = deque(maxlen=confirmations)
        self._confirmations = confirmations
        self._min_confidence = min_confidence

    def reset(self) -> None:
        self._recent.clear()

    def update(
        self, reading: VisionRecognizedState | None
    ) -> VisionRecognizedState | None:
        if reading is None or reading.confidence < self._min_confidence:
            self.reset()
            return None
        previous = self._recent[-1] if self._recent else None
        if previous is not None and not _compatible(previous, reading):
            self._recent.clear()
        self._recent.append(reading)
        if len(self._recent) < self._confirmations:
            return None
        rows = tuple(self._recent)
        latest = rows[-1]
        return VisionRecognizedState(
            latest.game_time_seconds,
            latest.radiant_networth,
            latest.dire_networth,
            latest.radiant_kills,
            latest.dire_kills,
            None,
            min(row.confidence for row in rows),
            latest.networth_advantage_side,
            latest.networth_advantage_min,
            latest.networth_advantage_max,
        )


def _compatible(
    previous: VisionRecognizedState, current: VisionRecognizedState
) -> bool:
    clock_delta = current.game_time_seconds - previous.game_time_seconds
    if not 0 <= clock_delta <= 10:
        return False
    if (
        previous.networth_advantage_side != current.networth_advantage_side
        or previous.networth_advantage_min != current.networth_advantage_min
        or previous.networth_advantage_max != current.networth_advantage_max
    ):
        return False
    for old, new in (
        (previous.radiant_kills, current.radiant_kills),
        (previous.dire_kills, current.dire_kills),
    ):
        if old is not None and new is not None and not 0 <= new - old <= 5:
            return False
    return True
