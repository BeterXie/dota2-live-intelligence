from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.api import create_app
from app.api.dependencies import require_loopback
from app.domain.draft import DraftSlot, DraftVersion
from app.domain.rosh import RoshAnalysis, RoshScoreResult
from app.infrastructure.stratz import StratzRoshError
from app.services.rosh import RoshAnalysisService
from tests.contract.test_matches_api import StubMatchService

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


def _draft(*, locked: bool = True) -> DraftVersion:
    return DraftVersion(
        "match-1",
        1,
        2,
        tuple(
            DraftSlot(
                1 if index <= 5 else 2,
                "radiant" if index <= 5 else "dire",
                ((index - 1) % 5) + 1,
                index,
            )
            for index in range(1, 11)
        ),
        "manual_correction",
        locked,
        "operator",
        NOW - timedelta(minutes=1),
    )


class Drafts:
    def __init__(self, draft: DraftVersion | None) -> None:
        self.draft = draft

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        if self.draft is None or self.draft.created_at > as_of:
            return None
        return self.draft


class Analyses:
    def __init__(self) -> None:
        self.values: list[RoshAnalysis] = []

    def record(self, analysis: RoshAnalysis) -> RoshAnalysis:
        for existing in self.values:
            if existing.result.input_hash == analysis.result.input_hash:
                return existing
        saved = replace(analysis, analysis_id=len(self.values) + 1)
        self.values.append(saved)
        return saved

    def latest_for_draft(
        self,
        match_id: str,
        map_number: int,
        draft_version: int,
        *,
        as_of: datetime,
    ) -> RoshAnalysis | None:
        eligible = [
            value
            for value in self.values
            if value.raybet_match_id == match_id
            and value.map_number == map_number
            and value.draft_version == draft_version
            and value.analyzed_at <= as_of
            and value.result.source_observed_at <= as_of
        ]
        return eligible[-1] if eligible else None


class Client:
    def __init__(self, error: StratzRoshError | None = None) -> None:
        self.calls = 0
        self.error = error

    def analyze(self, draft: DraftVersion, *, as_of: datetime) -> RoshScoreResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return RoshScoreResult(
            8.7,
            None,
            None,
            "radiant",
            0.8,
            "pure",
            0,
            int(as_of.timestamp()),
            int(as_of.timestamp()),
            as_of,
            ("radiant scaling window",),
            (("stratz_response_sha256", "b" * 64),),
            "dematus-rosh/test",
            "b" * 64,
            "a" * 64,
        )


def _app(service: RoshAnalysisService) -> TestClient:
    app = create_app(StubMatchService(), rosh_service=service)  # type: ignore[arg-type]
    app.dependency_overrides[require_loopback] = lambda: None
    return TestClient(app)


def test_locked_draft_run_is_idempotent_and_causally_readable() -> None:
    repository = Analyses()
    upstream = Client()
    service = RoshAnalysisService(
        upstream, repository, Drafts(_draft()), clock=lambda: NOW
    )
    client = _app(service)

    first = client.post("/api/matches/match-1/maps/1/rosh/run")
    retry = client.post("/api/matches/match-1/maps/1/rosh/run")
    before = client.get(
        "/api/matches/match-1/maps/1/rosh",
        params={"as_of": (NOW - timedelta(seconds=1)).isoformat()},
    )
    latest = client.get(
        "/api/matches/match-1/maps/1/rosh",
        params={"as_of": NOW.isoformat()},
    )

    assert first.status_code == 200 and retry.status_code == 200
    assert first.json()["analysis_id"] == retry.json()["analysis_id"] == 1
    assert len(repository.values) == 1
    assert before.json() is None
    assert latest.json() == first.json()
    assert set(first.json()) == {
        "analysis_id",
        "match_id",
        "map_number",
        "draft_version",
        "relative_advantage_score",
        "advantage_side",
        "confidence",
        "scoring_mode",
        "player_coverage_count",
        "factors",
        "formula_version",
        "source_observed_at",
        "analyzed_at",
    }
    assert "sha256" not in first.text
    assert "payload" not in first.text


def test_missing_unlocked_and_unconfigured_drafts_return_stable_blockers() -> None:
    missing = _app(
        RoshAnalysisService(Client(), Analyses(), Drafts(None), clock=lambda: NOW)
    ).post("/api/matches/match-1/maps/1/rosh/run")
    unlocked = _app(
        RoshAnalysisService(
            Client(), Analyses(), Drafts(_draft(locked=False)), clock=lambda: NOW
        )
    ).post("/api/matches/match-1/maps/1/rosh/run")
    unconfigured = _app(
        RoshAnalysisService(None, Analyses(), Drafts(_draft()), clock=lambda: NOW)
    ).post("/api/matches/match-1/maps/1/rosh/run")

    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "rosh.draft_not_found"
    assert unlocked.status_code == 409
    assert unlocked.json()["detail"]["code"] == "rosh.locked_draft_required"
    assert unconfigured.status_code == 503
    assert unconfigured.json()["detail"]["code"] == "rosh.stratz_not_configured"


def test_remote_run_is_rejected_and_upstream_details_are_not_leaked() -> None:
    service = RoshAnalysisService(
        Client(), Analyses(), Drafts(_draft()), clock=lambda: NOW
    )
    app = create_app(StubMatchService(), rosh_service=service)  # type: ignore[arg-type]
    assert (
        TestClient(app).post("/api/matches/match-1/maps/1/rosh/run").status_code == 403
    )

    secret = "private-token-in-upstream-payload"
    error = StratzRoshError(
        "stratz_graphql_error",
        retryable=False,
        category="graphql_auth_failure",
    )
    failing = _app(
        RoshAnalysisService(
            Client(error), Analyses(), Drafts(_draft()), clock=lambda: NOW
        )
    ).post("/api/matches/match-1/maps/1/rosh/run")

    assert failing.status_code == 502
    assert failing.json()["detail"] == {
        "code": "rosh.upstream_error",
        "category": "graphql_auth_failure",
        "retryable": False,
    }
    assert secret not in failing.text
