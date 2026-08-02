from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api import create_app
from app.api.dependencies import require_loopback
from app.domain.live_context import InputReference
from app.domain.strategy import StrategyRecommendation
from tests.contract.test_matches_api import StubMatchService

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


def _recommendation() -> StrategyRecommendation:
    return StrategyRecommendation(
        1,
        "match-1",
        1,
        "live-strategy/1.0.0",
        "observe",
        "radiant",
        "winner",
        None,
        1.8,
        None,
        0.52,
        None,
        0.7,
        "medium",
        ("Signals support radiant, but no calibrated value edge exists.",),
        ("strategy.model_probability_unavailable",),
        (InputReference("odds", "match-1:winner-map-1", NOW),),
        "c" * 64,
        NOW,
    )


class Service:
    def __init__(self) -> None:
        self.as_of: datetime | None = None

    def evaluate(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> StrategyRecommendation:
        self.as_of = as_of
        return _recommendation()

    def latest(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> StrategyRecommendation | None:
        self.as_of = as_of
        return _recommendation()

    def history(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
        limit: int = 50,
    ) -> tuple[StrategyRecommendation, ...]:
        self.as_of = as_of
        return (_recommendation(),)

    def list_history(
        self,
        *,
        as_of: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[StrategyRecommendation, ...]:
        self.as_of = as_of
        return (_recommendation(),)


def test_strategy_reads_are_causal_and_contract_is_replayable() -> None:
    service = Service()
    app = create_app(  # type: ignore[arg-type]
        StubMatchService(), strategy_service=service
    )
    client = TestClient(app)

    latest = client.get(
        "/api/matches/match-1/maps/1/strategy/latest",
        params={"as_of": NOW.isoformat()},
    )
    history = client.get(
        "/api/matches/match-1/maps/1/strategy/history",
        params={"as_of": NOW.isoformat(), "limit": 10},
    )
    all_history = client.get(
        "/api/strategy/history",
        params={"as_of": NOW.isoformat(), "limit": 10, "offset": 0},
    )

    assert latest.status_code == 200 and history.status_code == 200
    assert service.as_of == NOW
    payload = latest.json()
    assert set(payload) == {
        "recommendation_id",
        "match_id",
        "map_number",
        "strategy_version",
        "action",
        "recommended_side",
        "market_type",
        "minimum_price",
        "observed_price",
        "model_probability",
        "market_probability",
        "edge",
        "confidence",
        "risk_level",
        "reasons",
        "warnings",
        "context_references",
        "context_hash",
        "decided_at",
    }
    assert payload["action"] == "observe"
    assert payload["model_probability"] is None
    assert payload["context_references"][0]["input_type"] == "odds"
    assert history.json() == [payload]
    assert all_history.status_code == 200
    assert all_history.json() == [payload]
    assert "order" not in latest.text.casefold()


def test_loopback_can_evaluate_but_remote_client_cannot() -> None:
    service = Service()
    remote_app = create_app(  # type: ignore[arg-type]
        StubMatchService(), strategy_service=service
    )
    path = "/api/matches/match-1/maps/1/strategy/evaluate"
    assert TestClient(remote_app).post(path).status_code == 403

    local_app = create_app(  # type: ignore[arg-type]
        StubMatchService(), strategy_service=service
    )
    local_app.dependency_overrides[require_loopback] = lambda: None
    response = TestClient(local_app).post(path, params={"as_of": NOW.isoformat()})

    assert response.status_code == 200
    assert response.json()["action"] == "observe"
    assert service.as_of == NOW


def test_strategy_contract_rejects_naive_as_of_and_unsafe_limits() -> None:
    client = TestClient(
        create_app(  # type: ignore[arg-type]
            StubMatchService(), strategy_service=Service()
        )
    )

    assert (
        client.get(
            "/api/matches/match-1/maps/1/strategy/latest",
            params={"as_of": "2026-08-01T17:00:00"},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/matches/match-1/maps/1/strategy/history",
            params={"limit": 101},
        ).status_code
        == 422
    )
