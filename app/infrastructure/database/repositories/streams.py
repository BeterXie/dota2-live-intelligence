from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.engine import CursorResult

from app.domain.streams import StreamStatus
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class StreamRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def record(self, status: StreamStatus) -> bool:
        statement = text(
            """
            INSERT INTO stream_observations_v2 (
                raybet_match_id,
                available,
                source,
                error_code,
                observed_at
            ) VALUES (
                :raybet_match_id,
                :available,
                :source,
                :error_code,
                :observed_at
            )
            ON CONFLICT (raybet_match_id, observed_at) DO NOTHING
            """
        )
        with session_scope(self._session_factory) as session:
            result = cast(
                CursorResult[Any],
                session.execute(
                    statement,
                    {
                        "raybet_match_id": status.raybet_match_id,
                        "available": int(status.available),
                        "source": status.source,
                        "error_code": status.error_code,
                        "observed_at": status.observed_at,
                    },
                ),
            )
            return bool(result.rowcount)

    def latest(self, match_id: str, *, as_of: datetime) -> StreamStatus | None:
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        statement = text(
            """
            SELECT
                raybet_match_id,
                available,
                source,
                error_code,
                observed_at
            FROM stream_observations_v2
            WHERE raybet_match_id = :match_id
              AND observed_at <= :as_of
            ORDER BY observed_at DESC, observation_id DESC
            LIMIT 1
            """
        )
        with self._session_factory() as session:
            row = session.execute(
                statement, {"match_id": match_id, "as_of": as_of}
            ).mappings().one_or_none()
        if row is None:
            return None
        return StreamStatus(
            raybet_match_id=str(row["raybet_match_id"]),
            available=bool(row["available"]),
            source=str(row["source"]),
            error_code=(
                str(row["error_code"])
                if row["error_code"] is not None
                else None
            ),
            observed_at=utc_datetime(row["observed_at"], column="observed_at"),
        )
