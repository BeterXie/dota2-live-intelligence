from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.domain.draft import DraftSlot, DraftVersion
from app.domain.matches import MatchSummary
from app.domain.postmatch import OpenDotaIdentity
from app.domain.teams import ProviderTeamIdentity, ProviderTeamPair
from app.infrastructure.opendota import normalize_exact_match

NOW = datetime(2026, 8, 1, 18, tzinfo=UTC)


def _teams() -> ProviderTeamPair:
    return ProviderTeamPair(
        ProviderTeamIdentity(1, 11, 1001, 101, 10001, "manual", NOW),
        ProviderTeamIdentity(2, 22, 1002, 202, 10002, "manual", NOW),
    )


def _draft() -> DraftVersion:
    slots = tuple(
        DraftSlot(11 if side == "radiant" else 22, side, position, hero)
        for hero, (side, position) in enumerate(
            (
                *(("radiant", value) for value in range(1, 6)),
                *(("dire", value) for value in range(1, 6)),
            ),
            start=1,
        )
    )
    return DraftVersion("41", 1, 2, slots, "manual_correction", True, "op", NOW)


def _payload() -> dict[str, object]:
    return {
        "match_id": 9001,
        "start_time": int(NOW.timestamp()),
        "radiant_team_id": 101,
        "dire_team_id": 202,
        "leagueid": 303,
        "radiant_win": True,
        "duration": 2400,
        "radiant_score": 30,
        "dire_score": 20,
        "players": [
            *({"player_slot": slot, "hero_id": slot + 1} for slot in range(5)),
            *({"player_slot": slot, "hero_id": slot - 122} for slot in range(128, 133)),
        ],
    }


def test_opendota_result_requires_exact_team_league_schedule_and_draft() -> None:
    match = MatchSummary(
        "41", "League", "A", "B", NOW, 3, "5", NOW, 1001, 1002
    )
    observation = normalize_exact_match(
        _payload(),
        match=match,
        draft=_draft(),
        teams=_teams(),
        identity=OpenDotaIdentity(101, 202, 303),
        observed_at=NOW,
    )

    assert observation.match_id == 9001
    assert observation.radiant_heroes == (1, 2, 3, 4, 5)
    assert len(observation.evidence_hash) == 64

    conflict = _payload()
    conflict["leagueid"] = 404
    with pytest.raises(ValueError, match="identity_invalid"):
        normalize_exact_match(
            conflict,
            match=match,
            draft=_draft(),
            teams=_teams(),
            identity=OpenDotaIdentity(101, 202, 303),
            observed_at=NOW,
        )
