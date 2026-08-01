from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from app.domain.live_state import GameStateSnapshot
from app.services.game_states import GameStateService

NOW = datetime(2026, 8, 1, 12, tzinfo=UTC)


class Repository:
    def __init__(self) -> None:
        self.value: GameStateSnapshot | None = None

    def append_manual(self, snapshot: GameStateSnapshot) -> GameStateSnapshot:
        self.value = replace(snapshot, snapshot_id=1)
        return self.value

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None:
        return self.value


def test_manual_correction_is_full_confidence_and_replayable() -> None:
    repository = Repository()
    service = GameStateService(repository)

    saved = service.correct(
        "match-1",
        1,
        game_time_seconds=600,
        radiant_networth=20_000,
        dire_networth=18_500,
        radiant_kills=10,
        dire_kills=7,
        actor="operator",
        captured_at=NOW,
    )

    assert saved.snapshot_id == 1
    assert saved.source == "manual_correction" and saved.confidence == 1.0
    assert saved.networth_lead == 1_500
    assert service.latest("match-1", 1, as_of=NOW) == saved
