from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.domain.draft import DraftSlot, DraftVersion
from app.services.drafts import DraftService

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def slots() -> tuple[DraftSlot, ...]:
    return tuple(
        DraftSlot(1 if side == "radiant" else 2, side, position, hero_id)
        for hero_id, (side, position) in enumerate(
            (
                *(("radiant", position) for position in range(1, 6)),
                *(("dire", position) for position in range(1, 6)),
            ),
            start=1,
        )
    )


class Repository:
    def __init__(self) -> None:
        self.versions: list[DraftVersion] = []

    def save(
        self,
        *,
        match_id: str,
        map_number: int,
        slots: tuple[DraftSlot, ...],
        is_locked: bool,
        actor: str,
        created_at: datetime,
    ) -> DraftVersion:
        version = DraftVersion(
            match_id,
            map_number,
            len(self.versions) + 1,
            slots,
            "manual" if not self.versions else "manual_correction",
            is_locked,
            actor,
            created_at,
        )
        self.versions.append(version)
        return version

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        eligible = [version for version in self.versions if version.created_at <= as_of]
        return eligible[-1] if eligible else None


def test_save_then_lock_creates_append_only_locked_version() -> None:
    repository = Repository()
    service = DraftService(repository)
    draft = service.save_draft(
        "match-1", 1, slots=slots(), actor="operator", created_at=NOW
    )
    locked = service.lock(
        "match-1", 1, actor="operator", created_at=NOW.replace(second=1)
    )

    assert draft.version == 1 and not draft.is_locked
    assert locked.version == 2 and locked.is_locked
    assert locked.slots == draft.slots
    assert len(repository.versions) == 2


def test_duplicate_hero_is_rejected_before_write() -> None:
    valid = slots()
    invalid = (*valid[:-1], replace(valid[-1], hero_id=valid[0].hero_id))

    with pytest.raises(ValueError, match=r"draft\.hero_duplicate"):
        DraftService(Repository()).save_draft(
            "match-1", 1, slots=invalid, actor="operator", created_at=NOW
        )
