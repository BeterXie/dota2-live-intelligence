from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime

from app.domain.draft import DraftVersion
from app.domain.matches import MatchSummary
from app.domain.postmatch import OpenDotaIdentity, OpenDotaMatchObservation
from app.domain.teams import ProviderTeamPair


def normalize_exact_match(
    payload: Mapping[str, object],
    *,
    match: MatchSummary,
    draft: DraftVersion,
    teams: ProviderTeamPair,
    identity: OpenDotaIdentity,
    observed_at: datetime,
) -> OpenDotaMatchObservation:
    match_id = payload.get("match_id")
    start_time = payload.get("start_time")
    if (
        type(match_id) is not int
        or type(start_time) is not int
        or match.scheduled_at is None
    ):
        raise ValueError("postmatch.opendota_identity_invalid")
    radiant_provider_team = next(
        iter(
            {
                slot.canonical_team_id
                for slot in draft.slots
                if slot.side == "radiant"
            }
        )
    )
    radiant_team_id, dire_team_id = (
        (identity.opendota_team_one_id, identity.opendota_team_two_id)
        if radiant_provider_team == teams.team_one.canonical_team_id
        else (identity.opendota_team_two_id, identity.opendota_team_one_id)
        if radiant_provider_team == teams.team_two.canonical_team_id
        else (0, 0)
    )
    if (
        payload.get("radiant_team_id") != radiant_team_id
        or payload.get("dire_team_id") != dire_team_id
        or payload.get("leagueid") != identity.league_id
        or abs(start_time - int(match.scheduled_at.timestamp())) > 21600
    ):
        raise ValueError("postmatch.opendota_identity_invalid")
    players = payload.get("players")
    if not isinstance(players, list) or len(players) != 10:
        raise ValueError("postmatch.opendota_draft_invalid")
    heroes: dict[int, int] = {}
    for player in players:
        if (
            not isinstance(player, Mapping)
            or type(player.get("player_slot")) is not int
            or type(player.get("hero_id")) is not int
        ):
            raise ValueError("postmatch.opendota_draft_invalid")
        heroes[player["player_slot"]] = player["hero_id"]
    if set(heroes) != {*range(5), *range(128, 133)} or len(set(heroes.values())) != 10:
        raise ValueError("postmatch.opendota_draft_invalid")
    radiant_heroes = tuple(sorted(heroes[slot] for slot in range(5)))
    dire_heroes = tuple(sorted(heroes[slot] for slot in range(128, 133)))
    if set(radiant_heroes) != {
        slot.hero_id for slot in draft.slots if slot.side == "radiant"
    } or set(dire_heroes) != {
        slot.hero_id for slot in draft.slots if slot.side == "dire"
    }:
        raise ValueError("postmatch.opendota_draft_invalid")
    radiant_win, duration = payload.get("radiant_win"), payload.get("duration")
    radiant_score, dire_score = payload.get("radiant_score"), payload.get("dire_score")
    if type(radiant_win) is not bool:
        raise ValueError("postmatch.opendota_result_invalid")
    if type(duration) is not int or duration <= 0:
        raise ValueError("postmatch.opendota_result_invalid")
    if type(radiant_score) is not int or radiant_score < 0:
        raise ValueError("postmatch.opendota_result_invalid")
    if type(dire_score) is not int or dire_score < 0:
        raise ValueError("postmatch.opendota_result_invalid")
    evidence = {
        "schema": "dli_opendota_result_v1",
        "match_id": match_id,
        "radiant_team_id": radiant_team_id,
        "dire_team_id": dire_team_id,
        "leagueid": identity.league_id,
        "start_time": start_time,
        "radiant_win": radiant_win,
        "duration": duration,
        "radiant_score": radiant_score,
        "dire_score": dire_score,
        "radiant_heroes": list(radiant_heroes),
        "dire_heroes": list(dire_heroes),
    }
    digest = hashlib.sha256(
        json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return OpenDotaMatchObservation(
        match_id,
        radiant_team_id,
        dire_team_id,
        identity.league_id,
        start_time,
        radiant_win,
        duration,
        radiant_score,
        dire_score,
        radiant_heroes,
        dire_heroes,
        observed_at,
        digest,
    )
