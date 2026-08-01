from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.domain.matches import MatchSummary
from app.domain.odds import OddsGroup, OddsOutcome


def test_match_summary_rejects_naive_timestamps() -> None:
    with pytest.raises(ValueError, match="updated_at must be timezone-aware"):
        MatchSummary(
            raybet_match_id="match-1",
            tournament=None,
            team_one="Radiant",
            team_two="Dire",
            scheduled_at=None,
            best_of=3,
            status="live",
            updated_at=datetime(2026, 8, 1),
        )


def test_odds_group_requires_complete_unique_outcomes() -> None:
    observed_at = datetime(2026, 8, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="at least two"):
        OddsGroup(
            raybet_match_id="match-1",
            odds_group_id="winner-map-1",
            market_type="winner",
            period="map_1",
            observed_at=observed_at,
            outcomes=(OddsOutcome("radiant", "radiant", 1.8, "open"),),
        )
