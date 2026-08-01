from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import text

from app.domain.rosh import RoshAnalysis, RoshScoreResult
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class RoshAnalysisRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def record(self, analysis: RoshAnalysis) -> RoshAnalysis:
        result = analysis.result
        values = {
            "match_id": analysis.raybet_match_id,
            "map_number": analysis.map_number,
            "draft_version": analysis.draft_version,
            "formula_version": result.formula_version,
            "relative_advantage_score": result.relative_advantage_score,
            "radiant_score": result.radiant_score,
            "dire_score": result.dire_score,
            "advantage_side": result.advantage_side,
            "confidence": result.confidence,
            "scoring_mode": result.scoring_mode,
            "player_coverage_count": result.player_coverage_count,
            "source_week": result.source_week,
            "cache_week_start": result.cache_week_start,
            "source_observed_at": result.source_observed_at,
            "factors": list(result.factors),
            "source_references": dict(result.source_references),
            "input_hash": result.input_hash,
            "evidence_hash": result.evidence_hash,
            "analyzed_at": analysis.analyzed_at,
        }
        statement = text(
            """
            INSERT INTO rosh_analyses_v2 (
                raybet_match_id, map_number, draft_version, formula_version,
                relative_advantage_score, radiant_score, dire_score,
                advantage_side, confidence, scoring_mode, player_coverage_count,
                source_week, cache_week_start, source_observed_at,
                factors_json, source_ref_json, evidence_hash, input_hash, analyzed_at
            ) VALUES (
                :match_id, :map_number, :draft_version, :formula_version,
                :relative_advantage_score, :radiant_score, :dire_score,
                :advantage_side, :confidence, :scoring_mode,
                :player_coverage_count, :source_week, :cache_week_start,
                :source_observed_at,
                CAST(:factors AS jsonb), CAST(:source_references AS jsonb),
                :evidence_hash, :input_hash, :analyzed_at
            )
            ON CONFLICT (
                raybet_match_id, map_number, draft_version,
                formula_version, input_hash
            ) DO NOTHING
            RETURNING analysis_id
            """
        )
        database_values = {
            **values,
            "factors": json.dumps(values["factors"], separators=(",", ":")),
            "source_references": json.dumps(
                values["source_references"], sort_keys=True, separators=(",", ":")
            ),
        }
        with session_scope(self._session_factory) as session:
            analysis_id = session.execute(
                statement, database_values
            ).scalar_one_or_none()
            if analysis_id is None:
                analysis_id = session.execute(
                    text(
                        """
                        SELECT analysis_id FROM rosh_analyses_v2
                        WHERE raybet_match_id = :match_id
                          AND map_number = :map_number
                          AND draft_version = :draft_version
                          AND formula_version = :formula_version
                          AND input_hash = :input_hash
                        """
                    ),
                    database_values,
                ).scalar_one()
        return replace(analysis, analysis_id=int(analysis_id))

    def latest_for_draft(
        self,
        match_id: str,
        map_number: int,
        draft_version: int,
        *,
        as_of: datetime,
    ) -> RoshAnalysis | None:
        statement = text(
            """
            SELECT analysis_id, raybet_match_id, map_number, draft_version,
                   formula_version, relative_advantage_score, radiant_score,
                   dire_score, advantage_side, confidence, scoring_mode,
                   player_coverage_count, source_week, cache_week_start,
                   source_observed_at, factors_json, source_ref_json,
                   evidence_hash, input_hash, analyzed_at
            FROM rosh_analyses_v2
            WHERE raybet_match_id = :match_id
              AND map_number = :map_number
              AND draft_version = :draft_version
              AND analyzed_at <= :as_of
              AND source_observed_at <= :as_of
            ORDER BY analyzed_at DESC, analysis_id DESC
            LIMIT 1
            """
        )
        with self._session_factory() as session:
            row = (
                session.execute(
                    statement,
                    {
                        "match_id": match_id,
                        "map_number": map_number,
                        "draft_version": draft_version,
                        "as_of": as_of,
                    },
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        factors = row["factors_json"]
        references = row["source_ref_json"]
        advantage = str(row["advantage_side"])
        scoring_mode = str(row["scoring_mode"])
        if (
            not isinstance(factors, list)
            or not isinstance(references, dict)
            or advantage not in {"radiant", "dire", "even", "unknown"}
            or scoring_mode not in {"pure", "player_adjusted"}
        ):
            raise ValueError("rosh.stored_value_invalid")
        return RoshAnalysis(
            analysis_id=int(row["analysis_id"]),
            raybet_match_id=str(row["raybet_match_id"]),
            map_number=int(row["map_number"]),
            draft_version=int(row["draft_version"]),
            result=RoshScoreResult(
                relative_advantage_score=(
                    float(row["relative_advantage_score"])
                    if row["relative_advantage_score"] is not None
                    else None
                ),
                radiant_score=(
                    float(row["radiant_score"])
                    if row["radiant_score"] is not None
                    else None
                ),
                dire_score=(
                    float(row["dire_score"]) if row["dire_score"] is not None else None
                ),
                advantage_side=cast(
                    Literal["radiant", "dire", "even", "unknown"], advantage
                ),
                confidence=float(row["confidence"]),
                scoring_mode=cast(Literal["pure", "player_adjusted"], scoring_mode),
                player_coverage_count=int(row["player_coverage_count"]),
                source_week=int(row["source_week"]),
                cache_week_start=int(row["cache_week_start"]),
                source_observed_at=utc_datetime(
                    row["source_observed_at"], column="source_observed_at"
                ),
                factors=tuple(str(value) for value in factors),
                source_references=tuple(
                    sorted((str(key), str(value)) for key, value in references.items())
                ),
                formula_version=str(row["formula_version"]),
                evidence_hash=str(row["evidence_hash"]),
                input_hash=str(row["input_hash"]),
            ),
            analyzed_at=utc_datetime(row["analyzed_at"], column="analyzed_at"),
        )
