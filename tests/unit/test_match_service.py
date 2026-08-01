from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.odds import OddsGroup, OddsOutcome
from app.domain.streams import StreamStatus
from app.services.matches import MatchMapNotFoundError, MatchService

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

    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None:
        self.as_of_values.append(as_of)
        return StoredMatchDetail(self.match, 2)


class FakeOdds:
    def __init__(self, group: OddsGroup | None) -> None:
        self.group = group
        self.as_of: datetime | None = None

    def latest_complete_groups(
        self, match_ids: tuple[str, ...], *, as_of: datetime
    ) -> dict[str, OddsGroup]:
        self.as_of = as_of
        return {} if self.group is None else {match_ids[0]: self.group}

    def latest_complete_group_for_period(
        self,
        match_id: str,
        *,
        period: str,
        as_of: datetime,
    ) -> OddsGroup | None:
        self.as_of = as_of
        if self.group is None or self.group.period != period:
            return None
        return self.group


class FakeStreams:
    def __init__(self, status: StreamStatus | None) -> None:
        self.status = status

    def latest(self, match_id: str, *, as_of: datetime) -> StreamStatus | None:
        return self.status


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


def test_match_detail_selects_map_odds_and_safe_stream_status() -> None:
    stream_status = StreamStatus(
        "match-1",
        True,
        "raybet",
        AS_OF - timedelta(seconds=20),
    )
    detail = MatchService(
        FakeMatches(_match()),
        FakeOdds(_group(AS_OF - timedelta(seconds=30))),
        FakeStreams(stream_status),
    ).get_match("match-1", map_number=1, as_of=AS_OF)

    assert detail.maps == (1, 2, 3)
    assert detail.current_map == 2
    assert detail.selected_map == 1
    assert detail.item.latest_odds is not None
    assert detail.item.latest_odds.group.period == "map_1"
    assert detail.stream_readiness == "ready"
    assert detail.stream_status is not None
    assert detail.stream_status.freshness_seconds == 20
    assert detail.blockers == ()


def test_match_detail_rejects_map_outside_series() -> None:
    service = MatchService(FakeMatches(_match()), FakeOdds(None), FakeStreams(None))

    with pytest.raises(MatchMapNotFoundError):
        service.get_match("match-1", map_number=4, as_of=AS_OF)


def test_prematch_list_uses_only_isolated_prematch_odds() -> None:
    match = replace(_match(), status="1", phase="prematch")
    prematch = FakeOdds(_group(AS_OF - timedelta(seconds=30)))
    page = MatchService(
        FakeMatches(match),
        FakeOdds(None),
        prematch_odds=prematch,
    ).list_matches(limit=20, offset=0, status="prematch", as_of=AS_OF)

    latest = page.items[0].latest_odds
    assert latest is not None and latest.phase == "prematch"
    assert prematch.as_of == AS_OF
