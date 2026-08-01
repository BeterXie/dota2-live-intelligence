from __future__ import annotations

import json
from datetime import datetime
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.engine import CursorResult

from app.domain.matches import (
    MatchSummary,
    RayBetMatchObservation,
    StoredMatchDetail,
)
from app.infrastructure.database.repositories._mapping import (
    optional_utc_datetime,
    utc_datetime,
)
from app.infrastructure.database.session import SessionFactory, session_scope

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
    """Read and safely update the reused RayBet match table."""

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

    def upsert_observation(self, observation: RayBetMatchObservation) -> bool:
        """Persist an observation without regressing newer provider state.

        ``raw_json`` intentionally contains only a narrow normalized document.
        The collector never stores the upstream payload or any stream URL.
        Existing ``live_url`` values are left untouched on conflict because stream
        ownership belongs to the later process-local resolver migration.
        """

        safe_metadata = {
            "schema": "dli_raybet_match_v1",
            "id": observation.raybet_match_id,
            "game_id": 151,
            "tournament_name": observation.tournament,
            "start_time": (
                observation.scheduled_at.isoformat()
                if observation.scheduled_at is not None
                else None
            ),
            "round": (
                f"bo{observation.best_of}" if observation.best_of is not None else None
            ),
            "status": observation.status,
            "current_map": observation.current_map,
            "team": [
                {
                    "pos": 1,
                    "team_id": observation.team_one_id,
                    "team_name": observation.team_one,
                },
                {
                    "pos": 2,
                    "team_id": observation.team_two_id,
                    "team_name": observation.team_two,
                },
            ],
        }
        statement = text(
            """
            INSERT INTO raybet_matches (
                raybet_match_id,
                tournament,
                team_one,
                team_two,
                scheduled_at,
                best_of,
                status,
                live_url,
                raw_json,
                updated_at
            ) VALUES (
                :raybet_match_id,
                :tournament,
                :team_one,
                :team_two,
                :scheduled_at,
                :best_of,
                :status,
                NULL,
                :raw_json,
                :updated_at
            )
            ON CONFLICT (raybet_match_id) DO UPDATE SET
                tournament = EXCLUDED.tournament,
                team_one = EXCLUDED.team_one,
                team_two = EXCLUDED.team_two,
                scheduled_at = EXCLUDED.scheduled_at,
                best_of = EXCLUDED.best_of,
                status = EXCLUDED.status,
                raw_json = EXCLUDED.raw_json,
                updated_at = EXCLUDED.updated_at
            WHERE live_text_timestamp_utc(EXCLUDED.updated_at)
                  > live_text_timestamp_utc(raybet_matches.updated_at)
            """
        )
        values = {
            "raybet_match_id": observation.raybet_match_id,
            "tournament": observation.tournament,
            "team_one": observation.team_one,
            "team_two": observation.team_two,
            "scheduled_at": (
                observation.scheduled_at.isoformat()
                if observation.scheduled_at is not None
                else None
            ),
            "best_of": observation.best_of,
            "status": observation.status,
            "raw_json": json.dumps(
                safe_metadata,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            "updated_at": observation.observed_at.isoformat(),
        }
        with session_scope(self._session_factory) as session:
            result = cast(CursorResult[Any], session.execute(statement, values))
            return result.rowcount == 1

    def list_live_ids(self, *, as_of: datetime, limit: int = 100) -> tuple[str, ...]:
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        statement = text(
            """
            SELECT raybet_match_id
            FROM raybet_matches
            WHERE lower(status) IN ('2', 'live', 'in_progress', 'playing')
              AND live_text_timestamp_utc(updated_at) <= :as_of
            ORDER BY live_text_timestamp_utc(updated_at) DESC,
                     raybet_match_id ASC
            LIMIT :limit
            """
        )
        with self._session_factory() as session:
            return tuple(
                str(value)
                for value in session.execute(
                    statement, {"as_of": as_of, "limit": limit}
                ).scalars()
            )

    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail | None:
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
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
                raw_json,
                live_text_timestamp_utc(updated_at) AS updated_at
            FROM raybet_matches
            WHERE raybet_match_id = :match_id
              AND live_text_timestamp_utc(updated_at) <= :as_of
            """
        )
        with self._session_factory() as session:
            row = (
                session.execute(statement, {"match_id": match_id, "as_of": as_of})
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        current_map = None
        team_one_id = team_two_id = None
        try:
            metadata = json.loads(str(row["raw_json"] or "{}"))
        except (TypeError, ValueError, json.JSONDecodeError):
            metadata = {}
        if isinstance(metadata, dict):
            value = metadata.get("current_map")
            if type(value) is int and 1 <= value <= 10:
                current_map = value
            teams = metadata.get("team")
            if isinstance(teams, list):
                by_position = {
                    row.get("pos"): row.get("team_id")
                    for row in teams
                    if isinstance(row, dict)
                    and row.get("pos") in {1, 2}
                    and type(row.get("team_id")) is int
                    and int(row["team_id"]) > 0
                }
                team_one_id = by_position.get(1)
                team_two_id = by_position.get(2)
        return StoredMatchDetail(
            match=MatchSummary(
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
                team_one_id=team_one_id,
                team_two_id=team_two_id,
            ),
            current_map=current_map,
        )
