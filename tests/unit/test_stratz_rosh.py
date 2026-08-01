from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.draft import DraftSlot, DraftVersion
from app.infrastructure.stratz import StratzRoshClient, StratzRoshError
from app.infrastructure.stratz.scoring import (
    build_rosh_query_requests,
    normalize_rosh_analysis,
    score_rosh_lineups,
)

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


def _payloads() -> dict[str, dict[str, object]]:
    position_stats: dict[str, object] = {}
    time_stats: dict[str, object] = {}
    for position in range(1, 6):
        radiant = position
        dire = position + 5
        position_stats[f"heroesPos_{position}"] = [
            {"heroId": radiant, "matchCount": 100, "winCount": 60},
            {"heroId": dire, "matchCount": 100, "winCount": 40},
        ]
        rows: list[dict[str, int]] = []
        for hero, wins in ((radiant, (180, 100, 40)), (dire, (120, 80, 40))):
            rows.extend(
                {
                    "heroId": hero,
                    "time": minute,
                    "matchCount": matches,
                    "winCount": win_count,
                }
                for minute, matches, win_count in zip(
                    (20, 21, 22), (300, 200, 100), wins, strict=True
                )
            )
        time_stats[f"heroStatsByTime_{position}"] = rows
    synergy = {
        "matchUp_Prev_Week_1": [
            {
                "heroId": 1,
                "with": [{"heroId2": 2, "matchCount": 50, "synergy": 4}],
                "vs": [{"heroId2": 6, "matchCount": 100, "synergy": 3}],
            },
            {
                "heroId": 6,
                "with": [{"heroId2": 7, "matchCount": 100, "synergy": 2}],
                "vs": [{"heroId2": 1, "matchCount": 100, "synergy": 1}],
            },
        ],
        "matchUp_Prev_Week_2": [
            {
                "heroId": 1,
                "with": [{"heroId2": 2, "matchCount": 50, "synergy": 6}],
                "vs": [],
            }
        ],
        "matchUp_Prev_Week_3": [],
        "matchUp_Prev_Week_4": [],
    }
    return {
        "heroes_meta_positions": {"data": {"heroStats": position_stats}},
        "hero_stats_by_time_bracket": {"data": {"heroStats": time_stats}},
        "synergy": {"data": {"heroStats": synergy}},
    }


def _draft(*, players: bool = False) -> DraftVersion:
    slots = tuple(
        DraftSlot(
            canonical_team_id=1 if index <= 5 else 2,
            side="radiant" if index <= 5 else "dire",
            position=((index - 1) % 5) + 1,
            hero_id=index,
            player_id=1000 + index if players else None,
        )
        for index in range(1, 11)
    )
    return DraftVersion("match-1", 1, 2, slots, "manual", True, "operator", NOW)


@dataclass
class Response:
    status_code: int
    payload: object
    headers: Mapping[str, str]

    def json(self) -> object:
        return self.payload


class Post:
    def __init__(self, responses: list[Response]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, Mapping[str, object], Mapping[str, str]]] = []

    def __call__(
        self,
        url: str,
        *,
        json: Mapping[str, object],
        headers: Mapping[str, str],
        impersonate: str,
        timeout: float,
    ) -> Response:
        self.calls.append((url, json, headers))
        return self.responses.pop(0)


def _success_responses(*, players: bool = False) -> list[Response]:
    payloads = _payloads()
    responses = [
        Response(200, payloads[key], {})
        for key in (
            "heroes_meta_positions",
            "hero_stats_by_time_bracket",
            "synergy",
        )
    ]
    if players:
        highlight = {
            "matchCount": 30,
            "winCount": 18,
            "matchCountLastMonth": 10,
            "winCountLastMonth": 6,
            "impLastMonth": 5,
        }
        responses.append(
            Response(
                200,
                {
                    "data": {
                        "plus": {f"player_{index}": highlight for index in range(10)}
                    }
                },
                {},
            )
        )
    return responses


def test_three_queries_preserve_verified_pure_lineup_score() -> None:
    requests = build_rosh_query_requests(tuple(range(1, 11)), 1_800_000_000)
    scored = score_rosh_lineups(
        (1, 2, 3, 4, 5),
        (6, 7, 8, 9, 10),
        normalize_rosh_analysis(_payloads()),
    )

    assert tuple(requests) == (
        "heroes_meta_positions",
        "hero_stats_by_time_bracket",
        "synergy",
    )
    assert scored.pure_score == pytest.approx(8.7)
    assert scored.effective_score == scored.pure_score
    assert scored.scoring_mode == "pure"


def test_client_returns_only_safe_hash_references_and_full_player_adjustment() -> None:
    secret = "private-stratz-token"
    post = Post(_success_responses(players=True))
    result = StratzRoshClient(secret, post=post, clock=lambda: NOW).analyze(
        _draft(players=True), as_of=NOW
    )

    assert len(post.calls) == 4
    assert result.relative_advantage_score == pytest.approx(8.7)
    assert result.scoring_mode == "player_adjusted"
    assert result.player_coverage_count == 10
    assert len(result.source_references) == 4
    assert all(len(value) == 64 for _, value in result.source_references)
    assert secret not in repr(result)


def test_partial_player_identity_does_not_request_or_apply_player_data() -> None:
    draft = _draft(players=True)
    partial = DraftVersion(
        draft.raybet_match_id,
        draft.map_number,
        draft.version,
        (*draft.slots[:-1], DraftSlot(2, "dire", 5, 10, None)),
        draft.source,
        draft.is_locked,
        draft.created_by,
        draft.created_at,
    )
    post = Post(_success_responses())

    result = StratzRoshClient("token", post=post, clock=lambda: NOW).analyze(
        partial, as_of=NOW
    )

    assert len(post.calls) == 3
    assert result.scoring_mode == "pure"
    assert result.player_coverage_count == 0


def test_http_429_retries_with_bounded_retry_after() -> None:
    responses = [Response(429, {}, {"Retry-After": "2"}), *_success_responses()]
    post = Post(responses)
    delays: list[float] = []

    result = StratzRoshClient(
        "token", post=post, clock=lambda: NOW, sleeper=delays.append
    ).analyze(_draft(), as_of=NOW)

    assert result.relative_advantage_score == pytest.approx(8.7)
    assert delays == [2.0]
    assert len(post.calls) == 4


def test_auth_and_graphql_errors_are_safely_classified_without_secret() -> None:
    secret = "do-not-leak-this-token"
    auth = Post([Response(403, {"secret": secret}, {})])
    with pytest.raises(StratzRoshError) as raised:
        StratzRoshClient(secret, post=auth).analyze(_draft(), as_of=NOW)

    assert raised.value.category == "http_auth_failure"
    assert raised.value.retryable is False
    assert len(auth.calls) == 1
    assert secret not in str(raised.value)
    assert secret not in repr(raised.value)

    graphql = Post(
        [
            Response(
                200,
                {
                    "errors": [
                        {"extensions": {"code": "UNAUTHENTICATED"}, "token": secret}
                    ]
                },
                {},
            )
        ]
    )
    with pytest.raises(StratzRoshError) as graph_error:
        StratzRoshClient(secret, post=graphql).analyze(_draft(), as_of=NOW)
    assert graph_error.value.category == "graphql_auth_failure"
    assert secret not in str(graph_error.value)


def test_source_observation_time_never_precedes_requested_as_of() -> None:
    post = Post(_success_responses())
    result = StratzRoshClient(
        "token", post=post, clock=lambda: NOW - timedelta(seconds=5)
    ).analyze(_draft(), as_of=NOW)

    assert result.source_observed_at == NOW
