from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from app.domain.draft import DraftSlot, DraftVersion
from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.postmatch import CoreMapResult, PostmatchResult, parse_raybet_map_final
from app.domain.teams import ProviderTeamIdentity, ProviderTeamPair
from app.infrastructure.raybet.client import RayBetOddsResponse
from workers.postmatch import PostmatchWorker, parse_args

NOW = datetime(2026, 8, 1, 18, tzinfo=UTC)


def _payload(*, winner: int = 1) -> dict[str, object]:
    return {
        "id": "41",
        "game_id": 151,
        "team": [
            {"pos": 1, "team_id": 11},
            {"pos": 2, "team_id": 22},
        ],
        "odds": [
            {
                "odds_group_id": "g1",
                "match_stage": "r1",
                "group_short_name": "Winner",
                "tag": "win",
                "team_id": 11,
                "status": "5",
                "win": winner,
            },
            {
                "odds_group_id": "g1",
                "match_stage": "r1",
                "group_short_name": "Winner",
                "tag": "win",
                "team_id": 22,
                "status": "5",
                "win": 1 - winner,
            },
        ],
    }


def _draft() -> DraftVersion:
    slots = tuple(
        DraftSlot(101 if side == "radiant" else 202, side, position, hero)
        for hero, (side, position) in enumerate(
            (
                *(("radiant", value) for value in range(1, 6)),
                *(("dire", value) for value in range(1, 6)),
            ),
            start=1,
        )
    )
    return DraftVersion("41", 1, 2, slots, "manual_correction", True, "op", NOW)


def test_raybet_final_requires_complete_settled_winner_group() -> None:
    confirmed = parse_raybet_map_final(
        _payload(), 1, match_id="41", team_ids=(11, 22), observed_at=NOW
    )
    pending_payload = _payload()
    odds = pending_payload["odds"]
    assert isinstance(odds, list) and isinstance(odds[0], dict)
    odds[0]["status"] = "1"
    pending = parse_raybet_map_final(
        pending_payload, 1, match_id="41", team_ids=(11, 22), observed_at=NOW
    )
    duplicate_payload = _payload()
    duplicate_odds = duplicate_payload["odds"]
    assert isinstance(duplicate_odds, list)
    duplicate_odds.append(dict(duplicate_odds[0]))
    conflict = parse_raybet_map_final(
        duplicate_payload,
        1,
        match_id="41",
        team_ids=(11, 22),
        observed_at=NOW,
    )

    assert confirmed.status == "confirmed" and confirmed.winner_side == "team_one"
    assert pending.status == "pending"
    assert conflict.status == "conflict"
    assert len(confirmed.evidence_hash) == 64


class Matches:
    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail:
        return StoredMatchDetail(
            MatchSummary(
                match_id,
                "league",
                "A",
                "B",
                NOW,
                3,
                "5",
                NOW,
                11,
                22,
            ),
            1,
        )


class Drafts:
    def latest_locked(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion:
        return _draft()


class Teams:
    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair:
        return ProviderTeamPair(
            ProviderTeamIdentity(
                1, 101, raybet_team_one_id, 1001, 10001, "manual", NOW
            ),
            ProviderTeamIdentity(
                2, 202, raybet_team_two_id, 2002, 20002, "manual", NOW
            ),
        )


class Client:
    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        return RayBetOddsResponse(_payload(), NOW)


class UnavailableClient:
    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        return RayBetOddsResponse(None, NOW)


class Store:
    def __init__(self) -> None:
        self.saved: PostmatchResult | None = None

    def pending_candidates(self, *, limit: int) -> tuple[tuple[str, int], ...]:
        return (("41", 1),)

    def find_exact_core_result(
        self,
        match: MatchSummary,
        draft: DraftVersion,
        teams: ProviderTeamPair,
    ) -> CoreMapResult:
        return CoreMapResult(9001, "radiant", 2400, 30, 20, NOW, "b" * 64)

    def record(self, result: PostmatchResult) -> PostmatchResult:
        self.saved = replace(result, result_id=1)
        return self.saved

    def evaluate(self, result: PostmatchResult, *, evaluated_at: datetime) -> int:
        return 3


def test_worker_reconciles_sources_and_evaluates_without_orders() -> None:
    store = Store()
    summary = PostmatchWorker(
        Matches(), Drafts(), Teams(), store, Client(), clock=lambda: NOW
    ).collect_once()

    assert summary.confirmed == 1 and summary.evaluations == 3
    assert store.saved is not None and store.saved.winner_side == "radiant"
    assert store.saved.status == "confirmed"


def test_worker_keeps_missing_provider_result_pending() -> None:
    store = Store()
    summary = PostmatchWorker(
        Matches(), Drafts(), Teams(), store, UnavailableClient(), clock=lambda: NOW
    ).collect_once()

    assert summary.pending == 1
    assert summary.errors == 0
    assert store.saved is None


def test_postmatch_cli_supports_once_and_explicit_interval() -> None:
    arguments = parse_args(
        ["--once"],
        environ={"POSTMATCH_POLL_INTERVAL_SECONDS": "61", "POSTMATCH_MATCH_LIMIT": "8"},
    )
    assert arguments.once and arguments.interval == 61 and arguments.match_limit == 8
