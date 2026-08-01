from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.domain.draft import DraftSlot, DraftVersion
from app.domain.rosh import RoshAnalysis, RoshScoreResult
from app.services.rosh import RoshAnalysisService

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


def locked_draft(*, locked: bool = True) -> DraftVersion:
    slots = tuple(
        DraftSlot(
            1 if side == "radiant" else 2,
            side,
            position,
            hero_id,
        )
        for hero_id, (side, position) in enumerate(
            (
                *(("radiant", value) for value in range(1, 6)),
                *(("dire", value) for value in range(1, 6)),
            ),
            start=1,
        )
    )
    return DraftVersion(
        "match-1", 1, 2, slots, "manual_correction", locked, "operator", NOW
    )


class Client:
    def analyze(self, draft: DraftVersion, *, as_of: datetime) -> RoshScoreResult:
        return RoshScoreResult(
            8.7,
            None,
            None,
            "radiant",
            0.8,
            "pure",
            0,
            1_785_542_400,
            1_785_196_800,
            NOW,
            ("radiant scaling window",),
            (("stratz", "response-sha256"),),
            "dematus-rosh/test",
            "b" * 64,
            "a" * 64,
        )


class Repository:
    def record(self, analysis: RoshAnalysis) -> RoshAnalysis:
        return replace(analysis, analysis_id=1)


def test_locked_draft_produces_versioned_analysis() -> None:
    analysis = RoshAnalysisService(Client(), Repository()).run(
        locked_draft(), analyzed_at=NOW
    )

    assert analysis.analysis_id == 1
    assert analysis.draft_version == 2
    assert analysis.result.advantage_side == "radiant"
    assert analysis.result.relative_advantage_score == 8.7
    assert analysis.result.formula_version == "dematus-rosh/test"


def test_unlocked_draft_is_rejected_before_client_call() -> None:
    with pytest.raises(ValueError, match=r"rosh\.locked_draft_required"):
        RoshAnalysisService(Client(), Repository()).run(
            locked_draft(locked=False), analyzed_at=NOW
        )


def test_player_adjustment_requires_full_coverage() -> None:
    with pytest.raises(
        ValueError, match=r"rosh\.player_adjustment_full_coverage_required"
    ):
        RoshScoreResult(
            1.0,
            None,
            None,
            "radiant",
            0.8,
            "player_adjusted",
            9,
            1,
            1,
            NOW,
            (),
            (),
            "formula",
            "b" * 64,
            "a" * 64,
        )
