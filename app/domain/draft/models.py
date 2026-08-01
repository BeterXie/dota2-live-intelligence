from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class DraftSlot:
    canonical_team_id: int
    side: str
    position: int
    hero_id: int
    player_id: int | None = None


@dataclass(frozen=True, slots=True)
class DraftVersion:
    raybet_match_id: str
    map_number: int
    version: int
    slots: tuple[DraftSlot, ...]
    source: str
    is_locked: bool
    created_by: str
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.raybet_match_id.strip():
            raise ValueError("raybet_match_id is required")
        if not 1 <= self.map_number <= 10:
            raise ValueError("map_number must be between 1 and 10")
        if self.version <= 0:
            raise ValueError("version must be positive")
        if self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        if self.source not in {"manual", "manual_correction"}:
            raise ValueError("draft source is invalid")
        if not self.created_by.strip():
            raise ValueError("created_by is required")
        validate_draft_slots(self.slots)


def validate_draft_slots(slots: tuple[DraftSlot, ...]) -> None:
    if len(slots) != 10:
        raise ValueError("draft.exactly_ten_slots_required")
    heroes: set[int] = set()
    players: set[int] = set()
    teams_by_side: dict[str, set[int]] = {"radiant": set(), "dire": set()}
    positions_by_side: dict[str, set[int]] = {"radiant": set(), "dire": set()}
    for slot in slots:
        if slot.side not in teams_by_side:
            raise ValueError("draft.side_invalid")
        if not 1 <= slot.position <= 5:
            raise ValueError("draft.position_invalid")
        if slot.canonical_team_id <= 0 or slot.hero_id <= 0:
            raise ValueError("draft.identity_invalid")
        if slot.player_id is not None and slot.player_id <= 0:
            raise ValueError("draft.player_invalid")
        if slot.hero_id in heroes:
            raise ValueError("draft.hero_duplicate")
        if slot.player_id is not None and slot.player_id in players:
            raise ValueError("draft.player_duplicate")
        if slot.position in positions_by_side[slot.side]:
            raise ValueError("draft.position_duplicate")
        heroes.add(slot.hero_id)
        if slot.player_id is not None:
            players.add(slot.player_id)
        teams_by_side[slot.side].add(slot.canonical_team_id)
        positions_by_side[slot.side].add(slot.position)
    expected_positions = set(range(1, 6))
    if any(positions != expected_positions for positions in positions_by_side.values()):
        raise ValueError("draft.positions_incomplete")
    if any(len(teams) != 1 for teams in teams_by_side.values()):
        raise ValueError("draft.team_per_side_invalid")
    if teams_by_side["radiant"] == teams_by_side["dire"]:
        raise ValueError("draft.team_identity_conflict")
