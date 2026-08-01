from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime
from typing import cast

from sqlalchemy import bindparam, text
from sqlalchemy.engine import CursorResult, RowMapping

from app.domain.odds import (
    CollectedOddsGroup,
    CollectedOddsOutcome,
    OddsGroup,
    OddsOutcome,
)
from app.infrastructure.database.repositories._mapping import (
    decimal_price,
    utc_datetime,
)
from app.infrastructure.database.session import SessionFactory, session_scope


class PrematchOddsRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def insert_complete_group(self, group: CollectedOddsGroup) -> int:
        values = tuple(_outcome_values(group, outcome) for outcome in group.outcomes)
        statement = text(
            """
            INSERT INTO prematch_odds_snapshots_v2 (
                raybet_match_id, odds_id, odds_group_id, market_type, period,
                side, line, outcome_key, price, status, source_observed_at,
                evidence_hash, observed_at
            ) VALUES (
                :raybet_match_id, :odds_id, :odds_group_id, :market_type,
                :period, :side, :line, :outcome_key, :price, :status,
                :source_observed_at, :evidence_hash, :observed_at
            )
            ON CONFLICT (raybet_match_id, odds_id, observed_at) DO NOTHING
            """
        )
        with session_scope(self._session_factory) as session:
            inserted = sum(
                cast(CursorResult[object], session.execute(statement, row)).rowcount
                for row in values
            )
            if inserted not in {0, len(values)}:
                raise RuntimeError("prematch_odds.partial_idempotency_conflict")
            if inserted == 0:
                existing = set(
                    session.execute(
                        text(
                            """
                            SELECT evidence_hash FROM prematch_odds_snapshots_v2
                            WHERE raybet_match_id = :match_id
                              AND odds_id IN :odds_ids
                              AND observed_at = :observed_at
                            """
                        ).bindparams(bindparam("odds_ids", expanding=True)),
                        {
                            "match_id": group.raybet_match_id,
                            "odds_ids": tuple(row["odds_id"] for row in values),
                            "observed_at": group.observed_at,
                        },
                    ).scalars()
                )
                if existing != {str(row["evidence_hash"]) for row in values}:
                    raise ValueError("prematch_odds.observation_conflict")
        return inserted

    def latest_complete_group_for_period(
        self,
        match_id: str,
        *,
        period: str,
        as_of: datetime,
    ) -> OddsGroup | None:
        statement = text(
            """
            WITH complete_groups AS (
                SELECT odds_group_id, market_type, period, observed_at,
                       ROW_NUMBER() OVER (
                           ORDER BY observed_at DESC, odds_group_id ASC
                       ) AS rank
                FROM prematch_odds_snapshots_v2
                WHERE raybet_match_id = :match_id
                  AND period = :period
                  AND observed_at <= :as_of
                GROUP BY odds_group_id, market_type, period, observed_at
                HAVING COUNT(DISTINCT outcome_key) >= 2
            )
            SELECT snapshot.raybet_match_id, snapshot.odds_group_id,
                   snapshot.market_type, snapshot.period, snapshot.observed_at,
                   snapshot.side, snapshot.outcome_key, snapshot.price,
                   snapshot.status
            FROM complete_groups
            JOIN prematch_odds_snapshots_v2 AS snapshot
              ON snapshot.raybet_match_id = :match_id
             AND snapshot.odds_group_id = complete_groups.odds_group_id
             AND snapshot.market_type = complete_groups.market_type
             AND snapshot.period = complete_groups.period
             AND snapshot.observed_at = complete_groups.observed_at
            WHERE complete_groups.rank = 1
            ORDER BY snapshot.outcome_key
            """
        )
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    statement,
                    {"match_id": match_id, "period": period, "as_of": as_of},
                ).mappings()
            )
        return _group(rows) if rows else None


def _outcome_values(
    group: CollectedOddsGroup, item: CollectedOddsOutcome
) -> dict[str, object]:
    evidence = {
        "schema": "dli_raybet_prematch_odds_v1",
        "raybet_match_id": group.raybet_match_id,
        "odds_id": item.odds_id,
        "odds_group_id": group.odds_group_id,
        "market_type": group.market_type,
        "period": group.period,
        "side": item.side,
        "line": item.line,
        "outcome_key": item.outcome_key,
        "price": item.price,
        "status": item.status,
        "source_observed_at": (
            item.source_observed_at.isoformat()
            if item.source_observed_at is not None
            else None
        ),
        "observed_at": group.observed_at.isoformat(),
    }
    digest = hashlib.sha256(
        json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        **evidence,
        "source_observed_at": item.source_observed_at,
        "observed_at": group.observed_at,
        "evidence_hash": digest,
    }


def _group(rows: Sequence[RowMapping]) -> OddsGroup:
    first = rows[0]
    return OddsGroup(
        raybet_match_id=str(first["raybet_match_id"]),
        odds_group_id=str(first["odds_group_id"]),
        market_type=str(first["market_type"]),
        period=str(first["period"]),
        observed_at=utc_datetime(first["observed_at"], column="observed_at"),
        outcomes=tuple(
            OddsOutcome(
                side=row["side"] if isinstance(row["side"], str) else None,
                outcome_key=str(row["outcome_key"]),
                price=decimal_price(row["price"]),
                status=row["status"] if isinstance(row["status"], str) else None,
            )
            for row in rows
        ),
    )
