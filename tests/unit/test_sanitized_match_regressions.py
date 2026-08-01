from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest

from app.domain.draft import DraftSlot, DraftVersion
from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.odds import OddsGroup, OddsOutcome
from app.domain.postmatch import OpenDotaIdentity, parse_raybet_map_final
from app.domain.rosh import RoshAnalysis, RoshScoreResult
from app.domain.streams import StreamStatus
from app.domain.teams import ProviderTeamIdentity, ProviderTeamPair
from app.domain.vision import VisionObservation, VisionRecognizedState
from app.infrastructure.opendota import normalize_exact_match
from app.infrastructure.raybet import normalize_match, normalize_odds_response
from app.services.live_context import LiveMatchContextBuilder
from app.services.strategy_engine import StrategyEngine
from app.services.vision_observations import VisionObservationService

NOW = datetime(2026, 8, 1, 20, tzinfo=UTC)
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "sanitized_real_match_regressions.json"
)


def _cases() -> tuple[dict[str, object], ...]:
    document = cast(dict[str, object], json.loads(FIXTURE.read_text(encoding="utf-8")))
    values = document["cases"]
    assert isinstance(values, list) and 5 <= len(values) <= 10
    assert "identities are replaced" in str(document["provenance"])
    return tuple(cast(dict[str, object], value) for value in values)


CASES = _cases()


def _integer_pair(case: dict[str, object], key: str) -> tuple[int, int]:
    value = case[key]
    assert isinstance(value, list) and len(value) == 2
    first, second = value
    assert type(first) is int and type(second) is int
    return first, second


def _integer(case: dict[str, object], key: str) -> int:
    value = case[key]
    assert type(value) is int
    return value


def _number(case: dict[str, object], key: str) -> float:
    value = case[key]
    assert isinstance(value, (int, float)) and not isinstance(value, bool)
    return float(value)


def _match_row(case: dict[str, object]) -> dict[str, object]:
    raybet_one, raybet_two = _integer_pair(case, "raybet_team_ids")
    return {
        "id": str(case["match_id"]),
        "game_id": 151,
        "tournament_name": "Sanitized Fixed Invitational",
        "start_time": "2026-08-01T19:00:00Z",
        "round": f"bo{_integer(case, 'best_of')}",
        "status": 2,
        "current_map": _integer(case, "map_number"),
        "team": [
            {"pos": 1, "team_id": raybet_one, "team_name": "Team Alpha"},
            {"pos": 2, "team_id": raybet_two, "team_name": "Team Beta"},
        ],
    }


def _odds_payload(case: dict[str, object]) -> dict[str, object]:
    raybet_one, raybet_two = _integer_pair(case, "raybet_team_ids")
    map_number = _integer(case, "map_number")
    odds = [
        {
            "odds_id": f"{case['case_id']}-one",
            "odds_group_id": f"{case['case_id']}-winner",
            "team_id": raybet_one,
            "match_stage": f"r{map_number}",
            "group_short_name": "Winner",
            "tag": "win",
            "odds": 1.82,
        },
        {
            "odds_id": f"{case['case_id']}-two",
            "odds_group_id": f"{case['case_id']}-winner",
            "team_id": raybet_two,
            "match_stage": f"r{map_number}",
            "group_short_name": "Winner",
            "tag": "win",
            "odds": 2.08,
        },
    ]
    if case["odds"] == "incomplete":
        odds.pop()
    return {
        "id": str(case["match_id"]),
        "game_id": 151,
        "team": [
            {"pos": 1, "team_id": raybet_one},
            {"pos": 2, "team_id": raybet_two},
        ],
        "odds": odds,
    }


def _draft(case: dict[str, object]) -> DraftVersion | None:
    if case["draft"] == "missing":
        return None
    canonical_one, canonical_two = _integer_pair(case, "canonical_team_ids")
    slots = tuple(
        DraftSlot(
            canonical_one if side == "radiant" else canonical_two,
            side,
            position,
            hero_id,
        )
        for hero_id, (side, position) in enumerate(
            (
                *(("radiant", position) for position in range(1, 6)),
                *(("dire", position) for position in range(1, 6)),
            ),
            start=1,
        )
    )
    return DraftVersion(
        str(case["match_id"]),
        _integer(case, "map_number"),
        1,
        slots,
        "manual",
        True,
        "fixture",
        NOW - timedelta(seconds=18),
    )


def _team_pair(case: dict[str, object]) -> ProviderTeamPair | None:
    if case.get("provider_mapping") == "missing":
        return None
    canonical = _integer_pair(case, "canonical_team_ids")
    raybet = _integer_pair(case, "raybet_team_ids")
    opendota = _integer_pair(case, "opendota_team_ids")
    stratz = _integer_pair(case, "stratz_team_ids")
    return ProviderTeamPair(
        ProviderTeamIdentity(
            1, canonical[0], raybet[0], opendota[0], stratz[0], "fixture", NOW
        ),
        ProviderTeamIdentity(
            2, canonical[1], raybet[1], opendota[1], stratz[1], "fixture", NOW
        ),
    )


class _VisionStore:
    def record(self, observation: VisionObservation) -> VisionObservation:
        return replace(observation, observation_id=1)


class _Readers:
    def __init__(self, case: dict[str, object]) -> None:
        self.case = case
        observation = normalize_match(
            _match_row(case), match_type=1, observed_at=NOW - timedelta(seconds=20)
        )
        self.match = StoredMatchDetail(
            MatchSummary(
                observation.raybet_match_id,
                observation.tournament,
                observation.team_one,
                observation.team_two,
                observation.scheduled_at,
                observation.best_of,
                observation.status,
                observation.observed_at,
                observation.raybet_team_one_id,
                observation.raybet_team_two_id,
                observation.phase,
                1,
            ),
            observation.current_map,
        )
        normalized_odds = normalize_odds_response(
            _odds_payload(case),
            expected_match_id=str(case["match_id"]),
            observed_at=NOW - timedelta(seconds=10),
        )
        self.odds = (
            OddsGroup(
                normalized_odds[0].raybet_match_id,
                normalized_odds[0].odds_group_id,
                normalized_odds[0].market_type,
                normalized_odds[0].period,
                normalized_odds[0].observed_at,
                tuple(
                    OddsOutcome(
                        outcome.side,
                        outcome.outcome_key,
                        outcome.price,
                        outcome.status,
                    )
                    for outcome in normalized_odds[0].outcomes
                ),
            )
            if normalized_odds
            else None
        )
        self.draft = _draft(case)
        exact = bool(case["vision_exact"])
        networth_lead = int(_number(case, "networth_lead"))
        radiant = 25_000 + max(networth_lead, 0) if exact else None
        dire = 25_000 + max(-networth_lead, 0) if exact else None
        self.vision = VisionObservationService(_VisionStore()).observe(
            str(case["match_id"]),
            _integer(case, "map_number"),
            recognized=VisionRecognizedState(
                600,
                radiant,
                dire,
                12,
                9,
                False,
                _number(case, "vision_confidence"),
            ),
            frame_sha256="a" * 64,
            captured_at=NOW - timedelta(seconds=5),
        )
        self.teams = _team_pair(case)

    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail:
        return self.match

    def latest_complete_group_for_period(
        self, match_id: str, *, period: str, as_of: datetime
    ) -> OddsGroup | None:
        return self.odds

    def latest_locked(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        return self.draft

    def latest_manual(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> None:
        return None

    def latest_accepted(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> VisionObservation | None:
        return (
            self.vision
            if self.vision is not None and self.vision.acceptance == "accepted"
            else None
        )

    def latest(self, match_id: str, *, as_of: datetime) -> StreamStatus:
        return StreamStatus(match_id, True, "raybet", NOW - timedelta(seconds=5))

    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair | None:
        return self.teams

    def latest_for_draft(
        self,
        match_id: str,
        map_number: int,
        draft_version: int,
        *,
        as_of: datetime,
    ) -> RoshAnalysis | None:
        if self.draft is None:
            return None
        score = _number(self.case, "rosh_score")
        advantage = "radiant" if score > 0 else "dire" if score < 0 else "neutral"
        return RoshAnalysis(
            1,
            match_id,
            map_number,
            draft_version,
            RoshScoreResult(
                score,
                None,
                None,
                advantage,
                0.8,
                "pure",
                0,
                1,
                1,
                NOW - timedelta(seconds=7),
                (),
                (),
                "fixture-rosh/v1",
                "b" * 64,
                "c" * 64,
            ),
            NOW - timedelta(seconds=6),
        )


@pytest.mark.parametrize("case", CASES, ids=lambda case: str(case["case_id"]))
def test_sanitized_real_match_regression(case: dict[str, object]) -> None:
    readers = _Readers(case)
    context = LiveMatchContextBuilder(
        readers,
        readers,
        readers,
        readers,
        readers,
        readers,
        readers,
        readers,
    ).build(
        str(case["match_id"]), _integer(case, "map_number"), as_of=NOW
    )
    recommendation = StrategyEngine().evaluate(context)

    assert recommendation.action == case["expected_action"]
    expected_blocker = case["expected_blocker"]
    if expected_blocker is not None:
        assert expected_blocker in recommendation.warnings
        assert recommendation.action in {"no_action", "avoid"}


def test_fixed_fixture_covers_collection_context_strategy_and_postmatch() -> None:
    case = CASES[0]
    readers = _Readers(case)
    map_number = _integer(case, "map_number")
    context = LiveMatchContextBuilder(
        readers,
        readers,
        readers,
        readers,
        readers,
        readers,
        readers,
        readers,
    ).build(str(case["match_id"]), map_number, as_of=NOW)
    recommendation = StrategyEngine().evaluate(context)
    assert recommendation.action == "observe"
    assert recommendation.recommended_side == "radiant"
    assert readers.draft is not None and readers.teams is not None
    raybet_ids = _integer_pair(case, "raybet_team_ids")
    final_payload = _odds_payload(case)
    final_odds = cast(list[dict[str, object]], final_payload["odds"])
    for index, row in enumerate(final_odds):
        row.update({"status": "5", "win": 1 if index == 0 else 0})
    raybet_final = parse_raybet_map_final(
        final_payload,
        map_number,
        match_id=str(case["match_id"]),
        team_ids=raybet_ids,
        observed_at=NOW,
    )
    opendota_ids = _integer_pair(case, "opendota_team_ids")
    opendota = normalize_exact_match(
        {
            "match_id": 990001,
            "start_time": int(readers.match.match.scheduled_at.timestamp()),
            "radiant_team_id": opendota_ids[0],
            "dire_team_id": opendota_ids[1],
            "leagueid": 777,
            "radiant_win": True,
            "duration": 2400,
            "radiant_score": 31,
            "dire_score": 19,
            "players": [
                *(
                    {"player_slot": slot, "hero_id": slot + 1}
                    for slot in range(5)
                ),
                *(
                    {"player_slot": slot, "hero_id": slot - 122}
                    for slot in range(128, 133)
                ),
            ],
        },
        match=readers.match.match,
        draft=readers.draft,
        teams=readers.teams,
        identity=OpenDotaIdentity(opendota_ids[0], opendota_ids[1], 777),
        observed_at=NOW,
    )

    assert raybet_final.status == "confirmed"
    assert raybet_final.winner_side == "team_one"
    assert opendota.radiant_win is True
