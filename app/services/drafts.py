from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from app.domain.draft import DraftSlot, DraftVersion


class DraftWriter(Protocol):
    def save(
        self,
        *,
        match_id: str,
        map_number: int,
        slots: tuple[DraftSlot, ...],
        is_locked: bool,
        actor: str,
        created_at: datetime,
    ) -> DraftVersion: ...

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None: ...


class DraftNotFoundError(LookupError):
    pass


class DraftService:
    def __init__(self, repository: DraftWriter) -> None:
        self._repository = repository

    def latest(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None,
    ) -> DraftVersion | None:
        effective_as_of = as_of or datetime.now(UTC)
        if effective_as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        return self._repository.latest(
            match_id, map_number, as_of=effective_as_of.astimezone(UTC)
        )

    def save_draft(
        self,
        match_id: str,
        map_number: int,
        *,
        slots: tuple[DraftSlot, ...],
        actor: str,
        created_at: datetime | None = None,
    ) -> DraftVersion:
        effective_at = created_at or datetime.now(UTC)
        if effective_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        normalized_actor = actor.strip()
        if not normalized_actor:
            raise ValueError("draft.actor_required")
        return self._repository.save(
            match_id=match_id,
            map_number=map_number,
            slots=slots,
            is_locked=False,
            actor=normalized_actor,
            created_at=effective_at.astimezone(UTC),
        )

    def lock(
        self,
        match_id: str,
        map_number: int,
        *,
        actor: str,
        created_at: datetime | None = None,
    ) -> DraftVersion:
        effective_at = created_at or datetime.now(UTC)
        if effective_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        effective_at = effective_at.astimezone(UTC)
        normalized_actor = actor.strip()
        if not normalized_actor:
            raise ValueError("draft.actor_required")
        latest = self._repository.latest(
            match_id, map_number, as_of=effective_at
        )
        if latest is None:
            raise DraftNotFoundError(f"{match_id}:{map_number}")
        if latest.is_locked:
            return latest
        return self._repository.save(
            match_id=match_id,
            map_number=map_number,
            slots=latest.slots,
            is_locked=True,
            actor=normalized_actor,
            created_at=effective_at,
        )
