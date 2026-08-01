from __future__ import annotations

from datetime import datetime

from sqlalchemy import text

from app.domain.matches import MatchSummary
from app.infrastructure.database.repositories._mapping import (
    optional_utc_datetime,
    utc_datetime,
)
from app.infrastructure.database.session import SessionFactory

_STATUS_FILTER_SQL = """
(
    CAST(:status AS text) IS NULL
    OR (
        :status = 'live'
        AND lower(status) IN ('2', 'live', 'in_progress', 'playing')
    )
    OR (:status <> 'live' AND lower(status) = :status)
)
"""


class MatchRepository:
    """Read the reused RayBet match table through a narrow contract."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def count(self, *, status: str | None, as_of: datetime) -> int:
        statement = text(
            """
            SELECT COUNT(*)
            FROM raybet_matches
            WHERE """
            + _STATUS_FILTER_SQL
            + """
              AND live_text_timestamp_utc(updated_at) <= :as_of
            """
        )
        with self._session_factory() as session:
            return int(
                session.execute(
                    statement,
                    {"status": status, "as_of": as_of},
                ).scalar_one()
            )

    def list(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None,
        as_of: datetime,
    ) -> tuple[MatchSummary, ...]:
        statement = text(
            """
            SELECT
                raybet_match_id,
                tournament,
                team_one,
                team_two,
                live_text_timestamp_utc(scheduled_at) AS scheduled_at,
                best_of,
                status,
                live_text_timestamp_utc(updated_at) AS updated_at
            FROM raybet_matches
            WHERE """
            + _STATUS_FILTER_SQL
            + """
              AND live_text_timestamp_utc(updated_at) <= :as_of
            ORDER BY
                live_text_timestamp_utc(scheduled_at) ASC NULLS LAST,
                raybet_match_id ASC
            LIMIT :limit OFFSET :offset
            """
        )
        with self._session_factory() as session:
            rows = session.execute(
                statement,
                {
                    "limit": limit,
                    "offset": offset,
                    "status": status,
                    "as_of": as_of,
                },
            ).mappings()
            return tuple(
                MatchSummary(
                    raybet_match_id=str(row["raybet_match_id"]),
                    tournament=row["tournament"],
                    team_one=row["team_one"],
                    team_two=row["team_two"],
                    scheduled_at=optional_utc_datetime(
                        row["scheduled_at"], column="scheduled_at"
                    ),
                    best_of=row["best_of"],
                    status=row["status"],
                    updated_at=utc_datetime(row["updated_at"], column="updated_at"),
                )
                for row in rows
            )
