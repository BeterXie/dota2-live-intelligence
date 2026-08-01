"""Normalize RayBet match-list rows into the storage write contract."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.domain.matches import RayBetMatchObservation

DOTA2_GAME_ID = 151
_LOCAL_TIMEZONE = ZoneInfo("Asia/Shanghai")
_CURRENT_MAP_PATTERN = re.compile(r"^(?:r|map[_ -]?)([1-9])$", re.IGNORECASE)


class MatchNormalizationError(ValueError):
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


def _positive_int(value: object) -> int | None:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def _public_text(value: object, *, maximum: int) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split())
    if not normalized or len(normalized) > maximum:
        return None
    if any(ord(character) < 32 for character in normalized):
        return None
    return normalized


def _scheduled_at(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OverflowError, OSError, ValueError) as error:
            raise MatchNormalizationError("raybet_schedule_invalid") from error
    if not isinstance(value, str):
        raise MatchNormalizationError("raybet_schedule_invalid")
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise MatchNormalizationError("raybet_schedule_invalid") from error
    if parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=_LOCAL_TIMEZONE)
    return parsed.astimezone(UTC)


def _best_of(row: Mapping[str, object]) -> int | None:
    direct = _positive_int(row.get("best_of"))
    if direct is not None:
        return direct
    round_name = str(row.get("round") or "").strip().casefold()
    if round_name.startswith("bo") and round_name[2:].isdigit():
        return _positive_int(round_name[2:])
    return None


def _current_map(row: Mapping[str, object], best_of: int | None) -> int | None:
    for key in ("current_map", "map_number"):
        number = _positive_int(row.get(key))
        if number is not None:
            break
    else:
        number = None
        for key in ("match_stage", "stage"):
            match = _CURRENT_MAP_PATTERN.fullmatch(str(row.get(key) or "").strip())
            if match is not None:
                number = int(match.group(1))
                break
    if number is not None and best_of is not None and number > best_of:
        raise MatchNormalizationError("raybet_current_map_invalid")
    return number


def _teams(
    value: object,
) -> tuple[tuple[int | None, str], tuple[int | None, str]]:
    if not isinstance(value, list) or len(value) != 2:
        raise MatchNormalizationError("raybet_head_to_head_required")
    by_position: dict[int, tuple[int | None, str]] = {}
    for raw_team in value:
        if not isinstance(raw_team, Mapping) or type(raw_team.get("pos")) is not int:
            raise MatchNormalizationError("raybet_team_order_invalid")
        position = raw_team["pos"]
        if position not in {1, 2} or position in by_position:
            raise MatchNormalizationError("raybet_team_order_invalid")
        name = _public_text(raw_team.get("team_name"), maximum=200)
        if name is None:
            raise MatchNormalizationError("raybet_team_name_invalid")
        raw_team_id = raw_team.get("team_id")
        missing_team_id = raw_team_id is None or raw_team_id == ""
        team_id = None if missing_team_id else _positive_int(raw_team_id)
        if not missing_team_id and team_id is None:
            raise MatchNormalizationError("raybet_team_id_invalid")
        by_position[position] = (team_id, name)
    if by_position[1][1].casefold() == by_position[2][1].casefold():
        raise MatchNormalizationError("raybet_team_identity_conflict")
    return by_position[1], by_position[2]


def normalize_match(
    value: object,
    *,
    match_type: int,
    observed_at: datetime,
) -> RayBetMatchObservation:
    if observed_at.utcoffset() is None:
        raise ValueError("observed_at must be timezone-aware")
    if not isinstance(value, Mapping):
        raise MatchNormalizationError("raybet_match_not_object")
    if match_type not in {1, 2, 3}:
        raise MatchNormalizationError("raybet_match_type_invalid")
    match_id = str(value.get("id") or "")
    if not match_id.isdigit():
        raise MatchNormalizationError("raybet_match_id_invalid")
    if _positive_int(value.get("game_id")) != DOTA2_GAME_ID:
        raise MatchNormalizationError("raybet_game_id_invalid")
    if str(value.get("match_short_name") or "").strip().casefold() == "outright":
        raise MatchNormalizationError("raybet_head_to_head_required")
    team_one, team_two = _teams(value.get("team"))
    tournament = _public_text(value.get("tournament_name"), maximum=300)
    status_value = value.get("status")
    if isinstance(status_value, bool) or not isinstance(status_value, (int, str)):
        raise MatchNormalizationError("raybet_status_invalid")
    status = str(status_value).strip()
    if not status or len(status) > 50:
        raise MatchNormalizationError("raybet_status_invalid")
    best_of = _best_of(value)
    return RayBetMatchObservation(
        raybet_match_id=match_id,
        tournament=tournament,
        team_one=team_one[1],
        team_two=team_two[1],
        raybet_team_one_id=team_one[0],
        raybet_team_two_id=team_two[0],
        scheduled_at=_scheduled_at(value.get("start_time")),
        best_of=best_of,
        status=status,
        current_map=_current_map(value, best_of),
        phase="prematch" if match_type == 3 else "live",
        raybet_match_type=match_type,
        observed_at=observed_at.astimezone(UTC),
    )
