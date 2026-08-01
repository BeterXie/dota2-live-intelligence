from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from app.domain.draft import DraftVersion
from app.domain.rosh import RoshAnalysis, RoshScoreResult


class RoshClient(Protocol):
    def analyze(self, draft: DraftVersion, *, as_of: datetime) -> RoshScoreResult: ...


class RoshAnalysisStore(Protocol):
    def record(self, analysis: RoshAnalysis) -> RoshAnalysis: ...


class RoshAnalysisService:
    def __init__(self, client: RoshClient, repository: RoshAnalysisStore) -> None:
        self._client = client
        self._repository = repository

    def run(
        self, draft: DraftVersion, *, analyzed_at: datetime | None = None
    ) -> RoshAnalysis:
        if not draft.is_locked:
            raise ValueError("rosh.locked_draft_required")
        effective = analyzed_at or datetime.now(UTC)
        if effective.utcoffset() is None:
            raise ValueError("analyzed_at must be timezone-aware")
        effective = effective.astimezone(UTC)
        result = self._client.analyze(draft, as_of=effective)
        return self._repository.record(
            RoshAnalysis(
                analysis_id=None,
                raybet_match_id=draft.raybet_match_id,
                map_number=draft.map_number,
                draft_version=draft.version,
                result=result,
                analyzed_at=effective,
            )
        )
