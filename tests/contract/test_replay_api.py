from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api import create_app
from app.domain.postmatch import (
    PostmatchResult,
    ReplayDetail,
    ReplayRecommendation,
    StrategyEvaluation,
)
from app.services.replay import ReplayService
from tests.contract.test_matches_api import StubMatchService

NOW = datetime(2026, 8, 1, 18, tzinfo=UTC)


def _result() -> PostmatchResult:
    return PostmatchResult(
        1,
        "match-1",
        1,
        2,
        "confirmed",
        "radiant",
        "radiant",
        "radiant",
        9001,
        2400,
        30,
        20,
        (),
        "a" * 64,
        "b" * 64,
        "c" * 64,
        NOW,
    )


class Store:
    def list_confirmed(self, *, limit: int, offset: int) -> tuple[PostmatchResult, ...]:
        return (_result(),)

    def replay(self, match_id: str, map_number: int) -> ReplayDetail | None:
        if match_id == "missing":
            return None
        evaluation = StrategyEvaluation(2, 3, 1, 9001, "radiant", True, NOW)
        recommendation = ReplayRecommendation(
            3, "observe", "radiant", 0.7, "medium", ("aligned",), (), NOW, evaluation
        )
        return ReplayDetail(_result(), (recommendation,))


def test_replay_api_returns_result_and_evaluation_without_order_fields() -> None:
    app = create_app(StubMatchService(), replay_service=ReplayService(Store()))  # type: ignore[arg-type]
    client = TestClient(app)

    listing = client.get("/api/replay")
    detail = client.get("/api/replay/match-1/maps/1")

    assert listing.status_code == 200 and listing.json()[0]["dota_match_id"] == 9001
    assert detail.status_code == 200
    assert (
        detail.json()["recommendations"][0]["evaluation"]["recommendation_correct"]
        is True
    )
    assert "order" not in detail.text.casefold()
    assert client.get("/api/replay/missing/maps/1").status_code == 404
