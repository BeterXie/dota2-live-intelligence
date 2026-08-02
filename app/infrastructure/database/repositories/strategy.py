from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import text

from app.domain.live_context import InputReference
from app.domain.strategy import StrategyRecommendation
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class StrategyRecommendationRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def record(self, recommendation: StrategyRecommendation) -> StrategyRecommendation:
        values = {
            "match_id": recommendation.raybet_match_id,
            "map_number": recommendation.map_number,
            "strategy_version": recommendation.strategy_version,
            "action": recommendation.action,
            "recommended_side": recommendation.recommended_side,
            "market_type": recommendation.market_type,
            "minimum_price": recommendation.minimum_price,
            "observed_price": recommendation.observed_price,
            "model_probability": recommendation.model_probability,
            "market_probability": recommendation.market_probability,
            "edge": recommendation.edge,
            "confidence": recommendation.confidence,
            "risk_level": recommendation.risk_level,
            "reasons": json.dumps(recommendation.reasons, separators=(",", ":")),
            "warnings": json.dumps(recommendation.warnings, separators=(",", ":")),
            "context_references": json.dumps(
                [
                    {
                        "input_type": reference.input_type,
                        "identifier": reference.identifier,
                        "observed_at": reference.observed_at.isoformat(),
                    }
                    for reference in recommendation.context_references
                ],
                sort_keys=True,
                separators=(",", ":"),
            ),
            "context_hash": recommendation.context_hash,
            "decided_at": recommendation.decided_at,
        }
        with session_scope(self._session_factory) as session:
            recommendation_id = session.execute(
                text(
                    """
                    INSERT INTO strategy_recommendations_v2 (
                        raybet_match_id, map_number, strategy_version, action,
                        recommended_side, market_type, minimum_price,
                        observed_price, model_probability, market_probability,
                        edge, confidence, risk_level, reasons_json, warnings_json,
                        context_ref_json, context_hash, decided_at
                    ) VALUES (
                        :match_id, :map_number, :strategy_version, :action,
                        :recommended_side, :market_type, :minimum_price,
                        :observed_price, :model_probability, :market_probability,
                        :edge, :confidence, :risk_level,
                        CAST(:reasons AS jsonb), CAST(:warnings AS jsonb),
                        CAST(:context_references AS jsonb), :context_hash, :decided_at
                    )
                    ON CONFLICT (
                        raybet_match_id, map_number, strategy_version, context_hash
                    ) DO NOTHING
                    RETURNING recommendation_id
                    """
                ),
                values,
            ).scalar_one_or_none()
            if recommendation_id is None:
                recommendation_id = session.execute(
                    text(
                        """
                        SELECT recommendation_id
                        FROM strategy_recommendations_v2
                        WHERE raybet_match_id = :match_id
                          AND map_number = :map_number
                          AND strategy_version = :strategy_version
                          AND context_hash = :context_hash
                        """
                    ),
                    values,
                ).scalar_one()
        return replace(recommendation, recommendation_id=int(recommendation_id))

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> StrategyRecommendation | None:
        rows = self._read(match_id, map_number, as_of=as_of, limit=1)
        return rows[0] if rows else None

    def history(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime,
        limit: int,
    ) -> tuple[StrategyRecommendation, ...]:
        return self._read(match_id, map_number, as_of=as_of, limit=limit)

    def list_history(
        self, *, as_of: datetime, limit: int, offset: int
    ) -> tuple[StrategyRecommendation, ...]:
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    text(
                        """
                        SELECT recommendation_id, raybet_match_id, map_number,
                               strategy_version, action, recommended_side,
                               market_type, minimum_price, observed_price,
                               model_probability, market_probability, edge,
                               confidence, risk_level, reasons_json, warnings_json,
                               context_ref_json, context_hash, decided_at
                        FROM strategy_recommendations_v2
                        WHERE decided_at <= :as_of
                        ORDER BY decided_at DESC, recommendation_id DESC
                        LIMIT :limit OFFSET :offset
                        """
                    ),
                    {"as_of": as_of, "limit": limit, "offset": offset},
                ).mappings()
            )
        return tuple(_recommendation(row) for row in rows)

    def _read(
        self, match_id: str, map_number: int, *, as_of: datetime, limit: int
    ) -> tuple[StrategyRecommendation, ...]:
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    text(
                        """
                        SELECT recommendation_id, raybet_match_id, map_number,
                               strategy_version, action, recommended_side,
                               market_type, minimum_price, observed_price,
                               model_probability, market_probability, edge,
                               confidence, risk_level, reasons_json, warnings_json,
                               context_ref_json, context_hash, decided_at
                        FROM strategy_recommendations_v2
                        WHERE raybet_match_id = :match_id
                          AND map_number = :map_number
                          AND decided_at <= :as_of
                        ORDER BY decided_at DESC, recommendation_id DESC
                        LIMIT :limit
                        """
                    ),
                    {
                        "match_id": match_id,
                        "map_number": map_number,
                        "as_of": as_of,
                        "limit": limit,
                    },
                ).mappings()
            )
        return tuple(_recommendation(row) for row in rows)


def _recommendation(row: object) -> StrategyRecommendation:
    if not hasattr(row, "__getitem__"):
        raise ValueError("strategy.stored_value_invalid")
    record = cast(Mapping[str, object], row)
    reasons = record["reasons_json"]
    warnings = record["warnings_json"]
    references = record["context_ref_json"]
    action = str(record["action"])
    side = record["recommended_side"]
    risk = str(record["risk_level"])
    if (
        not isinstance(reasons, list)
        or not isinstance(warnings, list)
        or not isinstance(references, list)
        or action not in {"no_action", "observe", "consider_bet", "avoid"}
        or side not in {None, "radiant", "dire"}
        or risk not in {"low", "medium", "high"}
    ):
        raise ValueError("strategy.stored_value_invalid")
    parsed_references = tuple(_reference(value) for value in references)
    return StrategyRecommendation(
        recommendation_id=_required_int(record["recommendation_id"]),
        raybet_match_id=str(record["raybet_match_id"]),
        map_number=_required_int(record["map_number"]),
        strategy_version=str(record["strategy_version"]),
        action=cast(Literal["no_action", "observe", "consider_bet", "avoid"], action),
        recommended_side=cast(Literal["radiant", "dire"] | None, side),
        market_type=_optional_text(record["market_type"]),
        minimum_price=_optional_float(record["minimum_price"]),
        observed_price=_optional_float(record["observed_price"]),
        model_probability=_optional_float(record["model_probability"]),
        market_probability=_optional_float(record["market_probability"]),
        edge=_optional_float(record["edge"]),
        confidence=_required_float(record["confidence"]),
        risk_level=cast(Literal["low", "medium", "high"], risk),
        reasons=tuple(str(value) for value in reasons),
        warnings=tuple(str(value) for value in warnings),
        context_references=parsed_references,
        context_hash=str(record["context_hash"]),
        decided_at=utc_datetime(record["decided_at"], column="decided_at"),
    )


def _reference(value: object) -> InputReference:
    if not isinstance(value, dict):
        raise ValueError("strategy.stored_context_reference_invalid")
    observed = value.get("observed_at")
    if not isinstance(observed, str):
        raise ValueError("strategy.stored_context_reference_invalid")
    try:
        observed_at = datetime.fromisoformat(observed.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("strategy.stored_context_reference_invalid") from error
    return InputReference(
        str(value.get("input_type") or ""),
        str(value.get("identifier") or ""),
        observed_at,
    )


def _optional_text(value: object) -> str | None:
    return str(value) if value is not None else None


def _optional_float(value: object) -> float | None:
    return _required_float(value) if value is not None else None


def _required_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("strategy.stored_numeric_value_invalid")
    return int(value)


def _required_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("strategy.stored_numeric_value_invalid")
    return float(value)
