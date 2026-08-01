from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import bindparam, text

from app.domain.odds import OddsGroup, OddsOutcome, OddsQuote
from app.infrastructure.database.repositories._mapping import (
    decimal_price,
    utc_datetime,
)
from app.infrastructure.database.session import SessionFactory


class OddsRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def latest_complete_groups(
        self,
        match_ids: tuple[str, ...],
        *,
        as_of: datetime,
    ) -> dict[str, OddsGroup]:
        if not match_ids:
            return {}
        statement = text(
            """
            WITH complete_groups AS (
                SELECT
                    raybet_match_id,
                    odds_group_id,
                    market_type,
                    period,
                    received_at,
                    ROW_NUMBER() OVER (
                        PARTITION BY raybet_match_id
                        ORDER BY live_text_timestamp_utc(received_at) DESC,
                                 odds_group_id ASC
                    ) AS rank
                FROM odds_snapshots
                WHERE raybet_match_id IN :match_ids
                  AND live_text_timestamp_utc(received_at) <= :as_of
                  AND supported = 1
                  AND price > 1
                  AND odds_group_id IS NOT NULL
                GROUP BY
                    raybet_match_id,
                    odds_group_id,
                    market_type,
                    period,
                    received_at
                HAVING COUNT(DISTINCT outcome_key) >= 2
            )
            SELECT
                snapshots.raybet_match_id,
                snapshots.odds_group_id,
                snapshots.market_type,
                snapshots.period,
                live_text_timestamp_utc(snapshots.received_at) AS observed_at,
                snapshots.side,
                snapshots.outcome_key,
                snapshots.price,
                snapshots.status
            FROM complete_groups
            JOIN odds_snapshots AS snapshots
              ON snapshots.raybet_match_id = complete_groups.raybet_match_id
             AND snapshots.odds_group_id = complete_groups.odds_group_id
             AND snapshots.market_type = complete_groups.market_type
             AND snapshots.period = complete_groups.period
             AND snapshots.received_at = complete_groups.received_at
            WHERE complete_groups.rank = 1
              AND snapshots.supported = 1
              AND snapshots.price > 1
            ORDER BY snapshots.raybet_match_id, snapshots.outcome_key
            """
        ).bindparams(bindparam("match_ids", expanding=True))
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    statement,
                    {"match_ids": match_ids, "as_of": as_of},
                ).mappings()
            )
        grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
        for row in rows:
            grouped[str(row["raybet_match_id"])].append(dict(row))
        result: dict[str, OddsGroup] = {}
        for match_id, group_rows in grouped.items():
            first = group_rows[0]
            result[match_id] = OddsGroup(
                raybet_match_id=match_id,
                odds_group_id=str(first["odds_group_id"]),
                market_type=str(first["market_type"]),
                period=str(first["period"]),
                observed_at=utc_datetime(first["observed_at"], column="observed_at"),
                outcomes=tuple(
                    OddsOutcome(
                        side=row["side"] if isinstance(row["side"], str) else None,
                        outcome_key=str(row["outcome_key"]),
                        price=decimal_price(row["price"]),
                        status=(
                            row["status"] if isinstance(row["status"], str) else None
                        ),
                    )
                    for row in group_rows
                ),
            )
        return result

    def list_for_match(
        self,
        match_id: str,
        *,
        as_of: datetime,
        limit: int = 100,
    ) -> tuple[OddsQuote, ...]:
        statement = text(
            """
            SELECT
                id,
                raybet_match_id,
                odds_group_id,
                market_type,
                period,
                side,
                outcome_key,
                price,
                status,
                live_text_timestamp_utc(received_at) AS observed_at
            FROM odds_snapshots
            WHERE raybet_match_id = :match_id
              AND live_text_timestamp_utc(received_at) <= :as_of
              AND supported = 1
            ORDER BY live_text_timestamp_utc(received_at) DESC, id DESC
            LIMIT :limit
            """
        )
        with self._session_factory() as session:
            rows = session.execute(
                statement,
                {"match_id": match_id, "as_of": as_of, "limit": limit},
            ).mappings()
            return tuple(
                OddsQuote(
                    snapshot_id=int(row["id"]),
                    raybet_match_id=str(row["raybet_match_id"]),
                    odds_group_id=row["odds_group_id"],
                    market_type=str(row["market_type"]),
                    period=str(row["period"]),
                    side=row["side"],
                    outcome_key=str(row["outcome_key"]),
                    price=decimal_price(row["price"]),
                    status=row["status"],
                    observed_at=utc_datetime(row["observed_at"], column="observed_at"),
                )
                for row in rows
            )
