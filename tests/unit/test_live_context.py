from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.draft import DraftSlot, DraftVersion
from app.domain.live_state import GameStateSnapshot
from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.odds import OddsGroup, OddsOutcome
from app.domain.streams import StreamStatus
from app.domain.vision import VisionObservation, VisionRecognizedState
from app.services.live_context import LiveMatchContextBuilder

NOW = datetime(2026, 8, 1, 15, tzinfo=UTC)


def draft() -> DraftVersion:
    return DraftVersion(
        "match-1",
        1,
        2,
        tuple(
            DraftSlot(1 if side == "radiant" else 2, side, position, hero_id)
            for hero_id, (side, position) in enumerate(
                (
                    *(("radiant", value) for value in range(1, 6)),
                    *(("dire", value) for value in range(1, 6)),
                ),
                start=1,
            )
        ),
        "manual_correction",
        True,
        "operator",
        NOW - timedelta(seconds=20),
    )


class Readers:
    def __init__(self, *, complete: bool = True) -> None:
        self.complete = complete

    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail:
        return StoredMatchDetail(
            MatchSummary(
                match_id,
                "League",
                "Radiant",
                "Dire",
                NOW - timedelta(hours=1),
                3,
                "live",
                NOW - timedelta(seconds=10),
            ),
            1,
        )

    def latest_complete_group_for_period(
        self, match_id: str, *, period: str, as_of: datetime
    ) -> OddsGroup | None:
        if not self.complete:
            return None
        return OddsGroup(
            match_id,
            "group-1",
            "map_winner",
            period,
            NOW - timedelta(seconds=10),
            (
                OddsOutcome("team_one", "one", 1.8, "open"),
                OddsOutcome("team_two", "two", 2.1, "open"),
            ),
        )

    def latest_locked(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        return draft() if self.complete else None

    def latest_manual(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None:
        if not self.complete:
            return None
        return GameStateSnapshot(
            5,
            match_id,
            map_number,
            600,
            20_000,
            18_500,
            10,
            7,
            "manual_correction",
            1.0,
            NOW - timedelta(seconds=5),
            "operator",
        )

    def latest_accepted(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> VisionObservation | None:
        if not self.complete:
            return None
        return VisionObservation(
            7,
            match_id,
            map_number,
            VisionRecognizedState(610, 20_100, 18_600, 10, 7, True, 0.98),
            "accepted",
            "a" * 64,
            NOW - timedelta(seconds=2),
        )

    def latest(self, match_id: str, *, as_of: datetime) -> StreamStatus | None:
        if not self.complete:
            return None
        return StreamStatus(match_id, True, "raybet", NOW - timedelta(seconds=5))


def builder(readers: Readers) -> LiveMatchContextBuilder:
    return LiveMatchContextBuilder(readers, readers, readers, readers, readers, readers)


def test_context_uses_manual_authority_and_causal_complete_inputs() -> None:
    context = builder(Readers()).build("match-1", 1, as_of=NOW)

    assert context.game_state is not None
    assert context.game_state.source == "manual_correction"
    assert context.game_state.game_time_seconds == 600
    assert context.draft is not None and context.draft.is_locked
    assert context.odds is not None and len(context.odds.outcomes) == 2
    assert context.readiness.game_state == "ready"
    assert context.readiness.blockers == ("rosh.analysis_missing",)
    assert all(reference.observed_at <= NOW for reference in context.input_references)


def test_context_reports_missing_inputs_without_manufacturing_state() -> None:
    context = builder(Readers(complete=False)).build("match-1", 1, as_of=NOW)

    assert context.game_state is None
    assert context.odds is None
    assert context.draft is None
    assert set(context.readiness.blockers) == {
        "odds.complete_group_missing",
        "draft.locked_missing",
        "game_state.accepted_missing",
        "stream.status_missing",
        "rosh.analysis_missing",
    }
