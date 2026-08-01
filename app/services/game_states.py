from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from app.domain.live_state import GameStateSnapshot


class GameStateStore(Protocol):
    def append_manual(self, snapshot: GameStateSnapshot) -> GameStateSnapshot: ...
    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None: ...


class GameStateService:
    def __init__(self, repository: GameStateStore) -> None:
        self._repository = repository

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime | None
    ) -> GameStateSnapshot | None:
        effective = as_of or datetime.now(UTC)
        if effective.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        return self._repository.latest(
            match_id, map_number, as_of=effective.astimezone(UTC)
        )

    def correct(
        self,
        match_id: str,
        map_number: int,
        *,
        game_time_seconds: int,
        radiant_networth: int,
        dire_networth: int,
        radiant_kills: int | None,
        dire_kills: int | None,
        actor: str,
        captured_at: datetime | None = None,
    ) -> GameStateSnapshot:
        observed = captured_at or datetime.now(UTC)
        if observed.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        return self._repository.append_manual(
            GameStateSnapshot(
                snapshot_id=None,
                raybet_match_id=match_id,
                map_number=map_number,
                game_time_seconds=game_time_seconds,
                radiant_networth=radiant_networth,
                dire_networth=dire_networth,
                radiant_kills=radiant_kills,
                dire_kills=dire_kills,
                source="manual_correction",
                confidence=1.0,
                captured_at=observed.astimezone(UTC),
                created_by=actor.strip(),
            )
        )
