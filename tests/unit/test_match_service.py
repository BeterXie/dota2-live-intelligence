from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.matches import MatchSummary
from app.domain.odds import OddsGroup, OddsOutcome
from app.services.matches import MatchService

AS_OF = datetime(2026, 8, 1, 12, tzinfo=UTC)


class FakeMatches:
    def __init__(self, match: MatchSummary) -> None:
        self.match = match
        self.as_of_values: list[datetime] = []

    def count(self, *, status: str | None, as_of: datetime) -> int:
        self.as_of_values.append(as_of)
        return 1

    def list(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None,
        as_of: datetime,
    ) -> tuple[MatchSummary, ...]:
        self.as_of_values.append(as_of)
        return (self.match,)


class FakeOdds:
    def __init__(self, group: OddsGroup | None) -> None:
        self.group = group
        self.as_of: datetime | None = None

    def latest_complete_groups(
        self, match_ids: tuple[str, ...], *, as_of: datetime
    ) -> dict[str, OddsGroup]:
        self.as_of = as_of
        return {} if self.group is None else {match_ids[0]: self.group}


def _match() -> MatchSummary:
    return MatchSummary(
        raybet_match_id="match-1",
        tournament="The International",
        team_one="Radiant",
        team_two="Dire",
        scheduled_at=AS_OF + timedelta(hours=1),
        best_of=3,
        status="live",
        updated_at=AS_OF - timedelta(seconds=10),
    )


def _group(observed_at: datetime) -> OddsGroup:
    return OddsGroup(
        raybet_match_id="match-1",
        odds_group_id="winner-map-1",
        market_type="winner",
        period="map_1",
        observed_at=observed_at,
        outcomes=(
            OddsOutcome("radiant", "radiant", 1.8, "open"),
            OddsOutcome("dire", "dire", 2.1, "open"),
        ),
    )


def test_match_service_uses_one_as_of_and_reports_fresh_complete_odds() -> None:
    matches = FakeMatches(_match())
    odds = FakeOdds(_group(AS_OF - timedelta(seconds=30)))

    page = MatchService(matches, odds).list_matches(
        limit=20, offset=0, status="live", as_of=AS_OF
    )

    assert matches.as_of_values == [AS_OF, AS_OF]
    assert odds.as_of == AS_OF
    assert page.items[0].readiness.odds == "ready"
    assert page.items[0].latest_odds is not None
    assert page.items[0].latest_odds.freshness_seconds == 30


def test_match_service_marks_missing_and_stale_odds_with_stable_blockers() -> None:
    stale_page = MatchService(
        FakeMatches(_match()), FakeOdds(_group(AS_OF - timedelta(seconds=121)))
    ).list_matches(limit=20, offset=0, status=None, as_of=AS_OF)
    missing_page = MatchService(FakeMatches(_match()), FakeOdds(None)).list_matches(
        limit=20, offset=0, status=None, as_of=AS_OF
    )

    assert stale_page.items[0].readiness.odds == "stale"
    assert stale_page.items[0].readiness.blockers == ("odds.stale",)
    assert missing_page.items[0].readiness.odds == "missing"
    assert missing_page.items[0].readiness.blockers == (
        "odds.complete_group_missing",
    )
