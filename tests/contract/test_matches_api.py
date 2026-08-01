from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.api import create_app
from app.domain.matches import MatchSummary
from app.domain.odds import OddsGroup, OddsOutcome
from app.services.matches import (
    LatestOdds,
    MatchListItem,
    MatchListPage,
    Readiness,
)

AS_OF = datetime(2026, 8, 1, 12, tzinfo=UTC)


class StubMatchService:
    def __init__(self) -> None:
        self.call: dict[str, object] = {}

    def list_matches(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None,
        as_of: datetime | None,
    ) -> MatchListPage:
        self.call = {
            "limit": limit,
            "offset": offset,
            "status": status,
            "as_of": as_of,
        }
        match = MatchSummary(
            raybet_match_id="match-1",
            tournament="The International",
            team_one="Radiant",
            team_two="Dire",
            scheduled_at=AS_OF + timedelta(hours=1),
            best_of=3,
            status="live",
            updated_at=AS_OF - timedelta(seconds=10),
        )
        group = OddsGroup(
            raybet_match_id="match-1",
            odds_group_id="winner-map-1",
            market_type="winner",
            period="map_1",
            observed_at=AS_OF - timedelta(seconds=30),
            outcomes=(
                OddsOutcome("radiant", "radiant", 1.8, "open"),
                OddsOutcome("dire", "dire", 2.1, "open"),
            ),
        )
        return MatchListPage(
            items=(
                MatchListItem(
                    match=match,
                    source="raybet",
                    latest_odds=LatestOdds(group, "raybet", 30),
                    readiness=Readiness("ready", "ready", ()),
                ),
            ),
            total=1,
            limit=limit,
            offset=offset,
            as_of=AS_OF,
        )


def test_matches_contract_is_narrow_and_forwards_safe_filters() -> None:
    service = StubMatchService()
    client = TestClient(create_app(service))  # type: ignore[arg-type]

    response = client.get(
        "/api/matches",
        params={
            "limit": 25,
            "offset": 5,
            "status": "live",
            "as_of": "2026-08-01T12:00:00Z",
        },
    )

    assert response.status_code == 200
    assert service.call == {
        "limit": 25,
        "offset": 5,
        "status": "live",
        "as_of": AS_OF,
    }
    payload = response.json()
    assert set(payload) == {"items", "total", "limit", "offset", "as_of"}
    assert set(payload["items"][0]) == {
        "match_id",
        "tournament",
        "team_one",
        "team_two",
        "scheduled_at",
        "best_of",
        "status",
        "updated_at",
        "source",
        "latest_odds",
        "readiness",
    }
    assert payload["items"][0]["readiness"] == {
        "match": "ready",
        "odds": "ready",
        "blockers": [],
    }
    assert payload["items"][0]["latest_odds"]["freshness_seconds"] == 30
    assert "live_url" not in response.text
    assert "raw_json" not in response.text


def test_matches_contract_rejects_unsafe_pagination_status_and_naive_time() -> None:
    client = TestClient(create_app(StubMatchService()))  # type: ignore[arg-type]

    assert client.get("/api/matches", params={"limit": 101}).status_code == 422
    assert (
        client.get("/api/matches", params={"status": "live' OR true"}).status_code
        == 422
    )
    assert (
        client.get(
            "/api/matches", params={"as_of": "2026-08-01T12:00:00"}
        ).status_code
        == 422
    )
