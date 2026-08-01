"""Normalize only complete, supported RayBet live odds groups."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.domain.odds import CollectedOddsGroup, CollectedOddsOutcome

_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
_RACE = re.compile(r"first team to (?:get )?(\d+) kills", re.IGNORECASE)
_LOCAL_TIMEZONE = ZoneInfo("Asia/Shanghai")


class OddsNormalizationError(ValueError):
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


def _positive_int(value: object) -> int | None:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def _source_time(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or len(value) > 100:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=_LOCAL_TIMEZONE)
    return parsed.astimezone(UTC)


def _number(value: object) -> float | None:
    match = _NUMBER.search(str(value or ""))
    return float(match.group()) if match is not None else None


def _period(value: object) -> str | None:
    stage = str(value or "").strip().casefold()
    if re.fullmatch(r"r[1-9]", stage):
        return f"map_{stage[1:]}"
    return None


def _over_under_side(value: object, name: object) -> str | None:
    text = f"{value or ''} {name or ''}".strip().casefold()
    if text.startswith(("over", "o ", ">", "大于")) or " over " in f" {text} ":
        return "over"
    if text.startswith(("under", "u ", "<", "小于")) or " under " in f" {text} ":
        return "under"
    return None


def _market(
    item: Mapping[str, object], team_side: str | None
) -> tuple[str, str, str | None, float | None, str] | None:
    period = _period(item.get("match_stage"))
    if period is None:
        return None
    group = str(item.get("group_short_name") or item.get("group_name") or "").strip()
    group_lower = group.casefold()
    tag = str(item.get("tag") or "").strip().casefold()
    value = str(item.get("value") or "").strip()
    name = str(item.get("name") or "").strip()
    if group_lower == "winner" and tag == "win" and team_side is not None:
        return "winner", period, team_side, None, team_side
    if "total kills" in group_lower and tag == "ou":
        side = _over_under_side(value, name)
        line = _number(value) if _number(value) is not None else _number(name)
        if side is None or line is None or line > 150:
            return None
        market_type = "team_total_kills" if "$t" in group_lower else "total_kills"
        target_team = team_side
        if "$t1" in group_lower:
            target_team = "team_one"
        elif "$t2" in group_lower:
            target_team = "team_two"
        return (
            market_type,
            period,
            side,
            line,
            f"{target_team or 'both'}:{side}:{line}",
        )
    if "kill handicap" in group_lower and tag == "hdp":
        line = _number(value)
        if team_side is None or line is None:
            return None
        return "kill_handicap", period, team_side, line, f"{team_side}:{line}"
    race = _RACE.search(group)
    if race is not None and tag == "win" and team_side is not None:
        target = float(race.group(1))
        return "race_to_kills", period, team_side, target, f"{team_side}:{int(target)}"
    if "duration" in group_lower and tag == "ou":
        side = _over_under_side(value, name)
        line = _number(value) if _number(value) is not None else _number(name)
        if side is None or line is None or line > 120:
            return None
        return "duration", period, side, line, f"{side}:{line}"
    return None


def _team_sides(value: object) -> dict[str, str]:
    if not isinstance(value, list) or len(value) != 2:
        raise OddsNormalizationError("raybet_odds_team_identity_invalid")
    by_position: dict[int, int] = {}
    for team in value:
        if not isinstance(team, Mapping) or type(team.get("pos")) is not int:
            raise OddsNormalizationError("raybet_odds_team_identity_invalid")
        position = team["pos"]
        team_id = _positive_int(team.get("team_id"))
        if position not in {1, 2} or position in by_position or team_id is None:
            raise OddsNormalizationError("raybet_odds_team_identity_invalid")
        by_position[position] = team_id
    if len(set(by_position.values())) != 2:
        raise OddsNormalizationError("raybet_odds_team_identity_invalid")
    return {str(by_position[1]): "team_one", str(by_position[2]): "team_two"}


def _is_complete(group: CollectedOddsGroup) -> bool:
    sides = {outcome.side for outcome in group.outcomes}
    if group.market_type in {"winner", "kill_handicap", "race_to_kills"}:
        return sides == {"team_one", "team_two"}
    if group.market_type in {"total_kills", "team_total_kills", "duration"}:
        return sides == {"over", "under"} and len(
            {outcome.line for outcome in group.outcomes}
        ) == 1
    return False


def normalize_odds_response(
    result: Mapping[str, object],
    *,
    expected_match_id: str,
    observed_at: datetime,
) -> tuple[CollectedOddsGroup, ...]:
    if observed_at.utcoffset() is None:
        raise ValueError("observed_at must be timezone-aware")
    if str(result.get("id") or "") != expected_match_id:
        raise OddsNormalizationError("raybet_odds_identity_mismatch")
    if _positive_int(result.get("game_id")) != 151:
        raise OddsNormalizationError("raybet_odds_game_id_invalid")
    side_by_team_id = _team_sides(result.get("team"))
    raw_odds = result.get("odds")
    if not isinstance(raw_odds, list):
        raise OddsNormalizationError("raybet_odds_list_invalid")
    grouped: dict[
        tuple[str, str, str], list[CollectedOddsOutcome]
    ] = defaultdict(list)
    invalid_groups: set[tuple[str, str, str]] = set()
    for raw_item in raw_odds:
        if not isinstance(raw_item, Mapping):
            continue
        odds_id = str(raw_item.get("odds_id") or raw_item.get("id") or "")
        group_id = str(raw_item.get("odds_group_id") or "")
        raw_price = raw_item.get("odds")
        if isinstance(raw_price, bool) or not isinstance(raw_price, (int, float, str)):
            continue
        try:
            price = float(raw_price)
        except (TypeError, ValueError):
            continue
        if not odds_id or not group_id or not math.isfinite(price) or price <= 1:
            continue
        team_side = side_by_team_id.get(str(raw_item.get("team_id") or ""))
        market = _market(raw_item, team_side)
        if market is None:
            continue
        market_type, period, side, line, outcome_key = market
        group_key = (group_id, market_type, period)
        status_value = raw_item.get("status")
        status = None if status_value is None else str(status_value)[:50]
        outcome = CollectedOddsOutcome(
            odds_id=odds_id,
            side=side,
            line=line,
            outcome_key=outcome_key,
            price=price,
            status=status,
            source_observed_at=_source_time(raw_item.get("last_update")),
        )
        if any(
            existing.odds_id == odds_id or existing.outcome_key == outcome_key
            for existing in grouped[group_key]
        ):
            invalid_groups.add(group_key)
        grouped[group_key].append(outcome)
    complete: list[CollectedOddsGroup] = []
    for key, outcomes in grouped.items():
        if key in invalid_groups or len(outcomes) < 2:
            continue
        group = CollectedOddsGroup(
            raybet_match_id=expected_match_id,
            odds_group_id=key[0],
            market_type=key[1],
            period=key[2],
            observed_at=observed_at.astimezone(UTC),
            outcomes=tuple(sorted(outcomes, key=lambda outcome: outcome.outcome_key)),
        )
        if _is_complete(group):
            complete.append(group)
    return tuple(
        sorted(
            complete,
            key=lambda group: (
                group.period,
                group.market_type,
                group.odds_group_id,
            ),
        )
    )
