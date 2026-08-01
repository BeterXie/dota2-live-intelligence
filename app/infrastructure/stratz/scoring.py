# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

# Embedded GraphQL operations intentionally preserve readable field lines.

ROSH_MIN_TIME = 20
ROSH_MAX_TIME = 60
ROSH_GRAPH_WINDOW_RADIUS = 1
ROSH_HERO_BASE_PRIOR_MATCH_COUNT = 500
ROSH_HERO_TEMPO_PRIOR_MATCH_COUNT = 500
ROSH_HERO_TEMPO_WEIGHT = 0.35
ROSH_HERO_ADJUSTMENT_WEIGHT = 2.0
ROSH_SYNERGY_RELIABILITY_MATCH_COUNT = 100
ROSH_SYNERGY_ADJUSTMENT_CAP = 30.0
ROSH_PLAYER_IMPACT_CAP = 1.5
ROSH_TEAM_PLAYER_ADJUSTMENT_CAP = 2.5
ROSH_BRACKET_BASIC = "DIVINE_IMMORTAL"
WEEK_SECONDS = 604_800

HEROES_META_POSITIONS_QUERY = """\
query HeroesMetaPositionsByWeek($bracketBasicIds: [RankBracketBasicEnum], $week: Long, $heroIds: [Short]) {
  heroStats {
    heroesPos_1: stats(positionIds: [POSITION_1], bracketBasicIds: $bracketBasicIds, week: $week, heroIds: $heroIds) { heroId matchCount winCount }
    heroesPos_2: stats(positionIds: [POSITION_2], bracketBasicIds: $bracketBasicIds, week: $week, heroIds: $heroIds) { heroId matchCount winCount }
    heroesPos_3: stats(positionIds: [POSITION_3], bracketBasicIds: $bracketBasicIds, week: $week, heroIds: $heroIds) { heroId matchCount winCount }
    heroesPos_4: stats(positionIds: [POSITION_4], bracketBasicIds: $bracketBasicIds, week: $week, heroIds: $heroIds) { heroId matchCount winCount }
    heroesPos_5: stats(positionIds: [POSITION_5], bracketBasicIds: $bracketBasicIds, week: $week, heroIds: $heroIds) { heroId matchCount winCount }
  }
}
"""

HERO_STATS_BY_TIME_QUERY = """\
query GetHeroStatsByTime($bracketBasicIds: [RankBracketBasicEnum], $week: Long, $heroIds: [Short]) {
  heroStats {
    heroStatsByTime_1: stats(bracketBasicIds: $bracketBasicIds, positionIds: [POSITION_1], groupByTime: true, minTime: 20, maxTime: 62, week: $week, heroIds: $heroIds) { heroId time winCount matchCount }
    heroStatsByTime_2: stats(bracketBasicIds: $bracketBasicIds, positionIds: [POSITION_2], groupByTime: true, minTime: 20, maxTime: 62, week: $week, heroIds: $heroIds) { heroId time winCount matchCount }
    heroStatsByTime_3: stats(bracketBasicIds: $bracketBasicIds, positionIds: [POSITION_3], groupByTime: true, minTime: 20, maxTime: 62, week: $week, heroIds: $heroIds) { heroId time winCount matchCount }
    heroStatsByTime_4: stats(bracketBasicIds: $bracketBasicIds, positionIds: [POSITION_4], groupByTime: true, minTime: 20, maxTime: 62, week: $week, heroIds: $heroIds) { heroId time winCount matchCount }
    heroStatsByTime_5: stats(bracketBasicIds: $bracketBasicIds, positionIds: [POSITION_5], groupByTime: true, minTime: 20, maxTime: 62, week: $week, heroIds: $heroIds) { heroId time winCount matchCount }
  }
}
"""

SYNERGY_QUERY = """\
query Synergy($bracketBasicIds: [RankBracketBasicEnum], $matchLimit: Int, $take: Int, $currentWeek: Long!, $previousWeek1: Long!, $previousWeek2: Long!, $previousWeek3: Long!, $heroIds: [Short]) {
  heroStats {
    matchUp_Prev_Week_1: matchUp(bracketBasicIds: $bracketBasicIds, matchLimit: $matchLimit, take: $take, week: $currentWeek, heroIds: $heroIds) { heroId vs { heroId2 synergy matchCount } with { heroId2 synergy matchCount } }
    matchUp_Prev_Week_2: matchUp(bracketBasicIds: $bracketBasicIds, matchLimit: $matchLimit, take: $take, week: $previousWeek1, heroIds: $heroIds) { heroId vs { heroId2 synergy matchCount } with { heroId2 synergy matchCount } }
    matchUp_Prev_Week_3: matchUp(bracketBasicIds: $bracketBasicIds, matchLimit: $matchLimit, take: $take, week: $previousWeek2, heroIds: $heroIds) { heroId vs { heroId2 synergy matchCount } with { heroId2 synergy matchCount } }
    matchUp_Prev_Week_4: matchUp(bracketBasicIds: $bracketBasicIds, matchLimit: $matchLimit, take: $take, week: $previousWeek3, heroIds: $heroIds) { heroId vs { heroId2 synergy matchCount } with { heroId2 synergy matchCount } }
  }
}
"""

PLAYER_HIGHLIGHT_FIELDS = """\
      winCount
      matchCount
      impAllTime
      winCountLastMonth
      matchCountLastMonth
      impLastMonth
      winCountLastSixMonths
      matchCountLastSixMonths
      impLastSixMonths"""


@dataclass(frozen=True, slots=True)
class GraphQlRequest:
    operation_name: str
    query: str
    variables: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ScoredLineup:
    pure_score: float | None
    adjusted_score: float | None
    effective_score: float | None
    scoring_mode: Literal["pure", "player_adjusted"]
    player_coverage_count: int
    coverage: float
    factors: tuple[str, ...]


def build_rosh_query_requests(
    hero_ids: Sequence[int], week: int
) -> dict[str, GraphQlRequest]:
    heroes = list(dict.fromkeys(hero_ids))
    if len(heroes) != 10 or any(
        type(hero_id) is not int or hero_id <= 0 for hero_id in heroes
    ):
        raise ValueError("rosh.exactly_ten_unique_heroes_required")
    common: dict[str, object] = {
        "bracketBasicIds": ROSH_BRACKET_BASIC,
        "week": week,
        "heroIds": heroes,
    }
    return {
        "heroes_meta_positions": GraphQlRequest(
            "HeroesMetaPositionsByWeek", HEROES_META_POSITIONS_QUERY, common
        ),
        "hero_stats_by_time_bracket": GraphQlRequest(
            "GetHeroStatsByTime", HERO_STATS_BY_TIME_QUERY, common
        ),
        "synergy": GraphQlRequest(
            "Synergy",
            SYNERGY_QUERY,
            {
                "bracketBasicIds": ROSH_BRACKET_BASIC,
                "matchLimit": 0,
                "take": 200,
                "currentWeek": week,
                "previousWeek1": week - WEEK_SECONDS,
                "previousWeek2": week - 2 * WEEK_SECONDS,
                "previousWeek3": week - 3 * WEEK_SECONDS,
                "heroIds": heroes,
            },
        ),
    }


def build_player_highlights_request(
    hero_ids: Sequence[int], player_ids: Sequence[int]
) -> GraphQlRequest:
    if len(hero_ids) != 10 or len(player_ids) != 10:
        raise ValueError("rosh.player_coverage_requires_ten_slots")
    definitions: list[str] = []
    rows: list[str] = []
    variables: dict[str, object] = {}
    for index, (hero_id, player_id) in enumerate(
        zip(hero_ids, player_ids, strict=True)
    ):
        if hero_id <= 0 or player_id <= 0:
            raise ValueError("rosh.player_identity_invalid")
        alias = f"player_{index}"
        definitions.extend(
            (f"${alias}SteamAccountId: Long!", f"${alias}HeroId: Short!")
        )
        rows.append(
            f"    {alias}: playerHeroHighlight(steamAccountId: "
            f"${alias}SteamAccountId, heroId: ${alias}HeroId) {{\n"
            f"{PLAYER_HIGHLIGHT_FIELDS}\n    }}"
        )
        variables[f"{alias}SteamAccountId"] = player_id
        variables[f"{alias}HeroId"] = hero_id
    query = (
        f"query PlayerHeroHighlights({', '.join(definitions)}) {{\n"
        "  plus {\n" + "\n".join(rows) + "\n  }\n}"
    )
    return GraphQlRequest("PlayerHeroHighlights", query, variables)


def normalize_rosh_analysis(
    responses: Mapping[str, Mapping[str, object]],
) -> dict[str, dict[str, object]]:
    normalized: dict[str, dict[str, object]] = {}
    for key in ("heroes_meta_positions", "hero_stats_by_time_bracket", "synergy"):
        response = responses.get(key, {})
        data = response.get("data", response)
        hero_stats = data.get("heroStats", {}) if isinstance(data, Mapping) else {}
        normalized[key] = dict(hero_stats) if isinstance(hero_stats, Mapping) else {}
    return normalized


def normalize_player_highlights(
    response: Mapping[str, object],
) -> tuple[dict[str, object] | None, ...]:
    data = response.get("data", response)
    plus = data.get("plus", {}) if isinstance(data, Mapping) else {}
    if not isinstance(plus, Mapping):
        return (None,) * 10
    return tuple(
        _normalize_player_highlight(raw) if isinstance(raw, Mapping) else None
        for raw in (plus.get(f"player_{index}") for index in range(10))
    )


def score_rosh_lineups(
    radiant_heroes: Sequence[int],
    dire_heroes: Sequence[int],
    analysis: Mapping[str, Mapping[str, object]],
    *,
    player_highlights: Sequence[Mapping[str, object] | None] | None = None,
) -> ScoredLineup:
    if len(radiant_heroes) != 5 or len(dire_heroes) != 5:
        raise ValueError("rosh.five_heroes_per_side_required")
    radiant = [
        {"heroId": hero_id, "positionId": position}
        for position, hero_id in enumerate(radiant_heroes, start=1)
    ]
    dire = [
        {"heroId": hero_id, "positionId": position}
        for position, hero_id in enumerate(dire_heroes, start=1)
    ]
    coverage = 0
    player_adjustment = 0.0
    if player_highlights is not None:
        if len(player_highlights) != 10:
            raise ValueError("rosh.player_highlights_ten_slots_required")
        coverage = sum(value is not None for value in player_highlights)
        if coverage == 10:
            radiant_impact = sum(
                _player_impact(value) for value in player_highlights[:5]
            )
            dire_impact = sum(_player_impact(value) for value in player_highlights[5:])
            player_adjustment = _round(
                _clamp(
                    (radiant_impact - dire_impact) / 5,
                    -ROSH_TEAM_PLAYER_ADJUSTMENT_CAP,
                    ROSH_TEAM_PLAYER_ADJUSTMENT_CAP,
                ),
                1,
            )
    pure_table = _minute_table(radiant, dire, analysis, player_adjustment=0.0)
    pure_score = pure_table[-1]["score"] if pure_table else None
    adjusted_score: float | None = None
    mode: Literal["pure", "player_adjusted"] = "pure"
    if coverage == 10:
        adjusted_table = _minute_table(
            radiant, dire, analysis, player_adjustment=player_adjustment
        )
        adjusted_score = adjusted_table[-1]["score"] if adjusted_table else None
        mode = "player_adjusted"
    effective = adjusted_score if adjusted_score is not None else pure_score
    final_coverage = pure_table[-1]["coverage"] if pure_table else 0.0
    factors = (
        f"final relative advantage {effective:.1f}"
        if effective is not None
        else "relative advantage unavailable",
        f"position/time evidence coverage {final_coverage:.1f}%",
        (
            f"player adjustment {player_adjustment:+.1f} with 10/10 coverage"
            if mode == "player_adjusted"
            else f"pure lineup scoring; player coverage {coverage}/10"
        ),
    )
    return ScoredLineup(
        pure_score,
        adjusted_score,
        effective,
        mode,
        coverage,
        final_coverage / 100,
        factors,
    )


def _normalize_player_highlight(raw: Mapping[str, object]) -> dict[str, object]:
    all_matches = max(0, _integer(raw.get("matchCount")))
    all_wins = max(0, _integer(raw.get("winCount")))
    month_matches = max(0, _integer(raw.get("matchCountLastMonth")))
    month_wins = max(0, _integer(raw.get("winCountLastMonth")))
    six_matches = max(0, _integer(raw.get("matchCountLastSixMonths")))
    six_wins = max(0, _integer(raw.get("winCountLastSixMonths")))
    if month_matches > 0:
        recent_matches, recent_wins = month_matches, month_wins
        recent_imp = _number(raw.get("impLastMonth"))
    elif six_matches > 0:
        recent_matches, recent_wins = six_matches, six_wins
        recent_imp = _number(raw.get("impLastSixMonths"))
    else:
        recent_matches, recent_wins = all_matches, all_wins
        recent_imp = _number(raw.get("impAllTime"))
    return {
        "match_count": all_matches,
        "win_rate": _win_rate(all_wins, all_matches),
        "recent_match_count": recent_matches,
        "recent_win_rate": _win_rate(recent_wins, recent_matches),
        "recent_imp": recent_imp,
        "all_time_imp": _number(raw.get("impAllTime")),
    }


def _player_impact(value: Mapping[str, object] | None) -> float:
    if value is None:
        return 0.0
    matches = _integer(value.get("match_count"))
    win_rate = _number(value.get("win_rate"))
    if matches <= 0 or win_rate is None:
        return 0.0
    recent_matches = _integer(value.get("recent_match_count"))
    recent_win_rate = _number(value.get("recent_win_rate"))
    overall_diff = win_rate - 50
    recent_diff = recent_win_rate - 50 if recent_win_rate is not None else overall_diff
    imp = _number(value.get("recent_imp"))
    if imp is None:
        imp = _number(value.get("all_time_imp")) or 0.0
    impact = (
        overall_diff * _clamp(matches / 30, 0, 1) * 0.03
        + recent_diff * _clamp(recent_matches / 10, 0, 1) * 0.05
        + _clamp(imp / 20, -1.2, 1.2) * 0.35
    )
    return _round(_clamp(impact, -ROSH_PLAYER_IMPACT_CAP, ROSH_PLAYER_IMPACT_CAP), 2)


def _minute_table(
    radiant: Sequence[Mapping[str, int]],
    dire: Sequence[Mapping[str, int]],
    analysis: Mapping[str, Mapping[str, object]],
    *,
    player_adjustment: float,
) -> list[dict[str, float]]:
    positions = _position_data(analysis.get("heroes_meta_positions", {}))
    base = (
        _team_average(
            _position_effects(radiant, positions),
            _position_effects(dire, positions),
        )
        * ROSH_HERO_ADJUSTMENT_WEIGHT
    )
    graph = _graph_data(analysis.get("hero_stats_by_time_bracket", {}), positions)
    synergy = _synergy_offset(radiant, dire, analysis.get("synergy", {}))
    result: list[dict[str, float]] = []
    for minute in sorted(graph):
        bucket = graph[minute]
        radiant_tempo, dire_tempo = 0.0, 0.0
        matches, total_matches = 0, 0
        for side, picks in (("radiant", radiant), ("dire", dire)):
            for pick in picks:
                stat = bucket["heroes"].get(pick["positionId"], {}).get(pick["heroId"])
                if stat is None:
                    continue
                if side == "radiant":
                    radiant_tempo += stat["tempo"]
                else:
                    dire_tempo += stat["tempo"]
                matches += int(stat["matches"])
                total_matches += int(stat["total_matches"])
        tempo = _team_average(radiant_tempo, dire_tempo) * ROSH_HERO_ADJUSTMENT_WEIGHT
        score = _round(base + tempo + synergy + player_adjustment, 1)
        coverage = _round(matches / total_matches * 100, 1) if total_matches else 0.0
        result.append({"minute": float(minute), "score": score, "coverage": coverage})
    return result


def _position_data(raw: Mapping[str, object]) -> dict[int, dict[int, dict[str, float]]]:
    result: dict[int, dict[int, dict[str, float]]] = {}
    for position in range(1, 6):
        rows = raw.get(f"heroesPos_{position}", [])
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, Mapping):
                continue
            hero_id = row.get("heroId")
            matches = _number(row.get("matchCount"))
            wins = _number(row.get("winCount"))
            if (
                type(hero_id) is not int
                or matches is None
                or wins is None
                or matches <= 0
            ):
                continue
            raw_diff = wins / matches * 100 - 50
            confidence = matches / (matches + ROSH_HERO_BASE_PRIOR_MATCH_COUNT)
            result.setdefault(position, {})[hero_id] = {
                "raw_diff": raw_diff,
                "base": raw_diff * confidence,
            }
    return result


def _position_effects(
    picks: Sequence[Mapping[str, int]],
    data: Mapping[int, Mapping[int, Mapping[str, float]]],
) -> float:
    return sum(
        data.get(pick["positionId"], {}).get(pick["heroId"], {}).get("base", 0.0)
        for pick in picks
    )


def _team_average(radiant_total: float, dire_total: float) -> float:
    return radiant_total / 5 - dire_total / 5


def _graph_data(
    raw: Mapping[str, object],
    positions: Mapping[int, Mapping[int, Mapping[str, float]]],
) -> dict[int, dict[str, Any]]:
    graph: dict[int, dict[str, Any]] = {}
    for position in range(1, 6):
        raw_rows = raw.get(f"heroStatsByTime_{position}", [])
        candidates = raw_rows if isinstance(raw_rows, list) else []
        rows = [
            row
            for row in candidates
            if isinstance(row, Mapping)
            and type(row.get("heroId")) is int
            and _number(row.get("time")) is not None
            and _number(row.get("winCount")) is not None
            and _number(row.get("matchCount")) is not None
        ]
        rows.sort(key=lambda row: (int(row["heroId"]), int(row["time"])))
        normalized: list[dict[str, int]] = []
        totals: dict[int, int] = {}
        for index, row in enumerate(rows):
            hero_id = int(row["heroId"])
            matches, wins = int(row["matchCount"]), int(row["winCount"])
            following = rows[index + 1] if index + 1 < len(rows) else None
            same = following is not None and int(following.get("heroId", -1)) == hero_id
            if same and following is not None:
                minute_matches = max(0, matches - int(following.get("matchCount", 0)))
                minute_wins = max(0, wins - int(following.get("winCount", 0)))
            else:
                minute_matches = matches
                minute_wins = wins
            totals[hero_id] = totals.get(hero_id, 0) + minute_matches
            normalized.append(
                {
                    "hero": hero_id,
                    "minute": int(row["time"]),
                    "matches": minute_matches,
                    "wins": minute_wins,
                }
            )
        for index, row in enumerate(normalized):
            hero_id, minute = row["hero"], row["minute"]
            if not ROSH_MIN_TIME <= minute <= ROSH_MAX_TIME:
                continue
            raw_diff = positions.get(position, {}).get(hero_id, {}).get("raw_diff")
            if raw_diff is None:
                continue
            nearby = [
                item
                for item in normalized[max(0, index - 1) : index + 2]
                if item["hero"] == hero_id
            ]
            matches = sum(item["matches"] for item in nearby)
            wins = sum(item["wins"] for item in nearby)
            if matches <= 0:
                continue
            duration_diff = wins / matches * 100 - 50
            confidence = matches / (matches + ROSH_HERO_TEMPO_PRIOR_MATCH_COUNT)
            bucket = graph.setdefault(minute, {"heroes": {}})
            bucket["heroes"].setdefault(position, {})[hero_id] = {
                "tempo": (duration_diff - raw_diff)
                * confidence
                * ROSH_HERO_TEMPO_WEIGHT,
                "matches": row["matches"],
                "total_matches": totals[hero_id],
            }
    return graph


def _synergy_offset(
    radiant: Sequence[Mapping[str, int]],
    dire: Sequence[Mapping[str, int]],
    raw: Mapping[str, object],
) -> float:
    with_data: dict[int, dict[int, tuple[int, float]]] = {}
    vs_data: dict[int, dict[int, tuple[int, float]]] = {}
    for week in range(1, 5):
        rows = raw.get(f"matchUp_Prev_Week_{week}", [])
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, Mapping) or type(row.get("heroId")) is not int:
                continue
            hero = int(row["heroId"])
            for key, target in (("with", with_data), ("vs", vs_data)):
                values = row.get(key, [])
                for entry in values if isinstance(values, list) else []:
                    if (
                        not isinstance(entry, Mapping)
                        or type(entry.get("heroId2")) is not int
                    ):
                        continue
                    count = _number(entry.get("matchCount"))
                    synergy = _number(entry.get("synergy"))
                    if count is None or synergy is None:
                        continue
                    previous_count, previous_value = target.get(hero, {}).get(
                        int(entry["heroId2"]), (0, 0.0)
                    )
                    total = previous_count + int(count)
                    if total > 0:
                        weighted = (
                            previous_value * previous_count / total
                            + synergy * int(count) / total
                        )
                        target.setdefault(hero, {})[int(entry["heroId2"])] = (
                            total,
                            weighted,
                        )

    def value(
        data: Mapping[int, Mapping[int, tuple[int, float]]], left: int, right: int
    ) -> float | None:
        entry = data.get(left, {}).get(right)
        return (
            None
            if entry is None
            else entry[1]
            * _clamp(entry[0] / ROSH_SYNERGY_RELIABILITY_MATCH_COUNT, 0, 1)
        )

    def pair(left: int, right: int) -> float:
        forward, reverse = value(with_data, left, right), value(with_data, right, left)
        return (
            (forward + reverse) / 2
            if forward is not None and reverse is not None
            else (forward if forward is not None else reverse or 0.0)
        )

    radiant_with = sum(
        pair(radiant[left]["heroId"], radiant[right]["heroId"])
        for left in range(5)
        for right in range(left + 1, 5)
    )
    dire_with = sum(
        pair(dire[left]["heroId"], dire[right]["heroId"])
        for left in range(5)
        for right in range(left + 1, 5)
    )
    matchup = 0.0
    for radiant_pick in radiant:
        for dire_pick in dire:
            forward = value(vs_data, radiant_pick["heroId"], dire_pick["heroId"])
            reverse = value(vs_data, dire_pick["heroId"], radiant_pick["heroId"])
            if forward is not None and reverse is not None:
                matchup += (forward - reverse) / 2
            elif forward is not None:
                matchup += forward
            elif reverse is not None:
                matchup -= reverse
    return _clamp(
        radiant_with - dire_with + matchup,
        -ROSH_SYNERGY_ADJUSTMENT_CAP,
        ROSH_SYNERGY_ADJUSTMENT_CAP,
    )


def _integer(value: object) -> int:
    return (
        int(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else 0
    )


def _number(value: object) -> float | None:
    return (
        float(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else None
    )


def _win_rate(wins: int, matches: int) -> float | None:
    return _round(wins / matches * 100, 1) if matches > 0 else None


def _round(value: float, digits: int) -> float:
    quantum = Decimal(1).scaleb(-digits)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))
