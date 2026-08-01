from __future__ import annotations

from typing import Protocol

from app.domain.postmatch import PostmatchResult, ReplayDetail


class ReplayStore(Protocol):
    def list_confirmed(
        self, *, limit: int, offset: int
    ) -> tuple[PostmatchResult, ...]: ...

    def replay(self, match_id: str, map_number: int) -> ReplayDetail | None: ...


class ReplayService:
    def __init__(self, repository: ReplayStore) -> None:
        self._repository = repository

    def list(self, *, limit: int = 50, offset: int = 0) -> tuple[PostmatchResult, ...]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("replay.pagination_invalid")
        return self._repository.list_confirmed(limit=limit, offset=offset)

    def detail(self, match_id: str, map_number: int) -> ReplayDetail | None:
        return self._repository.replay(match_id, map_number)
