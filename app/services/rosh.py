from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from app.domain.draft import DraftVersion
from app.domain.rosh import RoshAnalysis, RoshScoreResult


class RoshClient(Protocol):
    def analyze(self, draft: DraftVersion, *, as_of: datetime) -> RoshScoreResult: ...


class RoshAnalysisStore(Protocol):
    def record(self, analysis: RoshAnalysis) -> RoshAnalysis: ...

    def latest_for_draft(
        self,
        match_id: str,
        map_number: int,
        draft_version: int,
        *,
        as_of: datetime,
    ) -> RoshAnalysis | None: ...


class RoshDraftReader(Protocol):
    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None: ...


class RoshNotConfiguredError(RuntimeError):
    pass


class RoshDraftNotFoundError(LookupError):
    pass


class RoshDraftUnlockedError(ValueError):
    pass


class RoshAnalysisService:
    def __init__(
        self,
        client: RoshClient | None,
        repository: RoshAnalysisStore,
        drafts: RoshDraftReader | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._client = client
        self._repository = repository
        self._drafts = drafts
        self._clock = clock or (lambda: datetime.now(UTC))

    def latest(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> RoshAnalysis | None:
        effective = self._effective_time(as_of)
        if self._drafts is None:
            raise RuntimeError("R.O.S.H. draft reader was not initialized")
        draft = self._drafts.latest(match_id, map_number, as_of=effective)
        if draft is None or not draft.is_locked:
            return None
        return self._repository.latest_for_draft(
            match_id, map_number, draft.version, as_of=effective
        )

    def run_for_match(self, match_id: str, map_number: int) -> RoshAnalysis:
        if self._drafts is None:
            raise RuntimeError("R.O.S.H. draft reader was not initialized")
        effective = self._effective_time(None)
        draft = self._drafts.latest(match_id, map_number, as_of=effective)
        if draft is None:
            raise RoshDraftNotFoundError(f"{match_id}:{map_number}")
        if not draft.is_locked:
            raise RoshDraftUnlockedError("rosh.locked_draft_required")
        return self.run(draft, analyzed_at=effective)

    def run(
        self, draft: DraftVersion, *, analyzed_at: datetime | None = None
    ) -> RoshAnalysis:
        if not draft.is_locked:
            raise ValueError("rosh.locked_draft_required")
        if self._client is None:
            raise RoshNotConfiguredError("rosh.stratz_not_configured")
        effective = self._effective_time(analyzed_at)
        result = self._client.analyze(draft, as_of=effective)
        completed_at = max(effective, result.source_observed_at)
        return self._repository.record(
            RoshAnalysis(
                analysis_id=None,
                raybet_match_id=draft.raybet_match_id,
                map_number=draft.map_number,
                draft_version=draft.version,
                result=result,
                analyzed_at=completed_at,
            )
        )

    def _effective_time(self, value: datetime | None) -> datetime:
        effective = value or self._clock()
        if effective.utcoffset() is None:
            raise ValueError("time must be timezone-aware")
        return effective.astimezone(UTC)
