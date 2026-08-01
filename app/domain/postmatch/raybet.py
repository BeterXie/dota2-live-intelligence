from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class RayBetFinalEvidence:
    status: Literal["pending", "confirmed", "conflict"]
    winner_side: Literal["team_one", "team_two"] | None
    reason: str
    evidence_hash: str
    observed_at: datetime


def parse_raybet_map_final(
    payload: Mapping[str, object],
    map_number: int,
    *,
    match_id: str,
    team_ids: tuple[int, int],
    observed_at: datetime,
) -> RayBetFinalEvidence:
    if observed_at.utcoffset() is None or not 1 <= map_number <= 5:
        raise ValueError("postmatch.raybet_boundary_invalid")
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()

    def result(
        status: Literal["pending", "confirmed", "conflict"],
        reason: str,
        winner: Literal["team_one", "team_two"] | None = None,
    ) -> RayBetFinalEvidence:
        return RayBetFinalEvidence(status, winner, reason, digest, observed_at)

    if str(payload.get("id") or "") != match_id or payload.get("game_id") != 151:
        return result("conflict", "postmatch.raybet_identity_conflict")
    raw_teams = payload.get("team")
    if not isinstance(raw_teams, list):
        return result("pending", "postmatch.raybet_team_missing")
    teams = [item for item in raw_teams if isinstance(item, Mapping)]
    try:
        teams.sort(key=lambda item: int(item.get("pos") or 0))
    except (TypeError, ValueError):
        return result("conflict", "postmatch.raybet_team_conflict")
    if len(teams) != 2 or tuple(item.get("team_id") for item in teams) != team_ids:
        return result("conflict", "postmatch.raybet_team_conflict")
    side_by_team = {team_ids[0]: "team_one", team_ids[1]: "team_two"}
    winners: set[str] = set()
    groups: dict[str, list[Mapping[str, object]]] = {}
    odds = payload.get("odds")
    for item in odds if isinstance(odds, list) else ():
        if not isinstance(item, Mapping):
            continue
        group_name = str(
            item.get("group_short_name") or item.get("group_name") or ""
        ).casefold()
        if (
            str(item.get("match_stage") or "").casefold() != f"r{map_number}"
            or group_name not in {"winner", "获胜者"}
            or str(item.get("tag") or "").casefold() != "win"
        ):
            continue
        group_id = str(item.get("odds_group_id") or "")
        if group_id:
            groups.setdefault(group_id, []).append(item)
    for rows in groups.values():
        by_side: dict[str, Mapping[str, object]] = {}
        invalid_group = False
        for item in rows:
            team_id = item.get("team_id")
            if type(team_id) is not int or team_id not in side_by_team:
                invalid_group = True
                break
            side = side_by_team[team_id]
            if side in by_side:
                invalid_group = True
                break
            by_side[side] = item
        if invalid_group:
            return result("conflict", "postmatch.raybet_market_conflict")
        if len(rows) != 2 or set(by_side) != {"team_one", "team_two"}:
            continue
        flags = {side: item.get("win") for side, item in by_side.items()}
        if any(str(item.get("status") or "") != "5" for item in by_side.values()):
            continue
        if set(flags.values()) != {0, 1}:
            return result("conflict", "postmatch.raybet_market_conflict")
        winners.add(next(side for side, won in flags.items() if won == 1))
    if not winners:
        return result("pending", "postmatch.raybet_final_missing")
    if len(winners) != 1:
        return result("conflict", "postmatch.raybet_market_conflict")
    winner = next(iter(winners))
    return result(
        "confirmed",
        "postmatch.raybet_final_confirmed",
        "team_one" if winner == "team_one" else "team_two",
    )
