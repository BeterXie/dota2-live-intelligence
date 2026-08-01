from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Literal, cast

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
        AND lower(snapshot.status) IN ('2', 'live', 'in_progress', 'playing')
    )
    OR (:status = 'prematch' AND snapshot.phase = 'prematch')
    OR (
        :status NOT IN ('live', 'prematch')
        AND lower(snapshot.status) = :status
    )
)
"""

_LATEST_SNAPSHOTS_SQL = """
WITH latest AS (
    SELECT DISTINCT ON (raybet_match_id)
        snapshot_id, raybet_match_id, phase, raybet_match_type, tournament,
        team_one_name, team_two_name, raybet_team_one_id,
        raybet_team_two_id, scheduled_at, best_of, status, current_map,
        observed_at
    FROM match_state_snapshots_v2
    WHERE observed_at <= :as_of
    ORDER BY raybet_match_id, observed_at DESC, snapshot_id DESC
)
"""


class MatchRepository:
    """Write the legacy projection and read DLI-owned causal state snapshots."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def count(self, *, status: str | None, as_of: datetime) -> int:
        statement = text(
            _LATEST_SNAPSHOTS_SQL
            + """
            SELECT COUNT(*) FROM latest AS snapshot
            WHERE """
            + _STATUS_FILTER_SQL
        )
        with self._session_factory() as session:
            return int(
                session.execute(
                    statement, {"status": status, "as_of": as_of}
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
            _LATEST_SNAPSHOTS_SQL
            + """
            SELECT * FROM latest AS snapshot
            WHERE """
            + _STATUS_FILTER_SQL
            + """
            ORDER BY scheduled_at ASC NULLS LAST, raybet_match_id ASC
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
            return tuple(_summary(row) for row in rows)

    def upsert_observation(self, observation: RayBetMatchObservation) -> bool:
        """Append changed match state, then refresh the legacy compatibility row."""

        safe_metadata = _safe_metadata(observation)
        state_hash = hashlib.sha256(
            json.dumps(
                safe_metadata,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        snapshot_values = {
            "raybet_match_id": observation.raybet_match_id,
            "phase": observation.phase,
            "raybet_match_type": observation.raybet_match_type,
            "tournament": observation.tournament,
            "team_one_name": observation.team_one,
            "team_two_name": observation.team_two,
            "raybet_team_one_id": observation.raybet_team_one_id,
            "raybet_team_two_id": observation.raybet_team_two_id,
            "scheduled_at": observation.scheduled_at,
            "best_of": observation.best_of,
            "status": observation.status,
            "current_map": observation.current_map,
            "state_hash": state_hash,
            "observed_at": observation.observed_at,
        }
        projection_values = {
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
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"dli-match-state:{observation.raybet_match_id}"},
            )
            same_time_hash = session.execute(
                text(
                    """
                    SELECT state_hash FROM match_state_snapshots_v2
                    WHERE raybet_match_id = :raybet_match_id
                      AND observed_at = :observed_at
                    """
                ),
                snapshot_values,
            ).scalar_one_or_none()
            if same_time_hash is not None:
                if str(same_time_hash) != state_hash:
                    raise ValueError("match_state.observation_conflict")
                return False
            latest = (
                session.execute(
                    text(
                        """
                        SELECT state_hash, observed_at
                        FROM match_state_snapshots_v2
                        WHERE raybet_match_id = :raybet_match_id
                        ORDER BY observed_at DESC, snapshot_id DESC LIMIT 1
                        """
                    ),
                    snapshot_values,
                )
                .mappings()
                .one_or_none()
            )
            if latest is not None and utc_datetime(
                latest["observed_at"], column="observed_at"
            ) > observation.observed_at:
                return False
            changed = latest is None or str(latest["state_hash"]) != state_hash
            if changed:
                session.execute(
                    text(
                        """
                        INSERT INTO match_state_snapshots_v2 (
                            raybet_match_id, phase, raybet_match_type, tournament,
                            team_one_name, team_two_name, raybet_team_one_id,
                            raybet_team_two_id, scheduled_at, best_of, status,
                            current_map, state_hash, observed_at
                        ) VALUES (
                            :raybet_match_id, :phase, :raybet_match_type,
                            :tournament, :team_one_name, :team_two_name,
                            :raybet_team_one_id, :raybet_team_two_id,
                            :scheduled_at, :best_of, :status, :current_map,
                            :state_hash, :observed_at
                        )
                        """
                    ),
                    snapshot_values,
                )
            projection = cast(
                CursorResult[Any],
                session.execute(_PROJECTION_UPSERT, projection_values),
            )
            if projection.rowcount not in {0, 1}:
                raise RuntimeError("match_state.projection_write_invalid")
            return changed

    def list_live_ids(self, *, as_of: datetime, limit: int = 100) -> tuple[str, ...]:
        return self.list_phase_ids(phase="live", as_of=as_of, limit=limit)

    def list_phase_ids(
        self,
        *,
        phase: Literal["prematch", "live"],
        as_of: datetime,
        limit: int = 100,
    ) -> tuple[str, ...]:
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        status_clause = (
            "AND lower(snapshot.status) IN ('2', 'live', 'in_progress', 'playing')"
            if phase == "live"
            else ""
        )
        statement = text(
            _LATEST_SNAPSHOTS_SQL
            + f"""
            SELECT snapshot.raybet_match_id
            FROM latest AS snapshot
            WHERE snapshot.phase = :phase
              {status_clause}
            ORDER BY snapshot.observed_at DESC, snapshot.raybet_match_id ASC
            LIMIT :limit
            """
        )
        with self._session_factory() as session:
            return tuple(
                str(value)
                for value in session.execute(
                    statement,
                    {"phase": phase, "as_of": as_of, "limit": limit},
                ).scalars()
            )

    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail | None:
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        statement = text(
            """
            SELECT
                snapshot_id, raybet_match_id, phase, raybet_match_type,
                tournament, team_one_name, team_two_name,
                raybet_team_one_id, raybet_team_two_id, scheduled_at, best_of,
                status, current_map, observed_at
            FROM match_state_snapshots_v2
            WHERE raybet_match_id = :match_id AND observed_at <= :as_of
            ORDER BY observed_at DESC, snapshot_id DESC LIMIT 1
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
        return StoredMatchDetail(
            match=_summary(row),
            current_map=(
                int(row["current_map"]) if row["current_map"] is not None else None
            ),
        )


def _safe_metadata(observation: RayBetMatchObservation) -> dict[str, object]:
    return {
        "schema": "dli_raybet_match_v2",
        "id": observation.raybet_match_id,
        "game_id": 151,
        "phase": observation.phase,
        "raybet_match_type": observation.raybet_match_type,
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
                "raybet_team_id": observation.raybet_team_one_id,
                "team_name": observation.team_one,
            },
            {
                "pos": 2,
                "raybet_team_id": observation.raybet_team_two_id,
                "team_name": observation.team_two,
            },
        ],
    }


def _summary(row: object) -> MatchSummary:
    mapping = row  # SQLAlchemy RowMapping at runtime.
    return MatchSummary(
        raybet_match_id=str(mapping["raybet_match_id"]),  # type: ignore[index]
        tournament=mapping["tournament"],  # type: ignore[index]
        team_one=mapping["team_one_name"],  # type: ignore[index]
        team_two=mapping["team_two_name"],  # type: ignore[index]
        scheduled_at=optional_utc_datetime(
            mapping["scheduled_at"], column="scheduled_at"  # type: ignore[index]
        ),
        best_of=mapping["best_of"],  # type: ignore[index]
        status=mapping["status"],  # type: ignore[index]
        updated_at=utc_datetime(
            mapping["observed_at"], column="observed_at"  # type: ignore[index]
        ),
        raybet_team_one_id=(
            int(mapping["raybet_team_one_id"])  # type: ignore[index]
            if mapping["raybet_team_one_id"] is not None  # type: ignore[index]
            else None
        ),
        raybet_team_two_id=(
            int(mapping["raybet_team_two_id"])  # type: ignore[index]
            if mapping["raybet_team_two_id"] is not None  # type: ignore[index]
            else None
        ),
        phase=str(mapping["phase"]),  # type: ignore[index,arg-type]
        snapshot_id=int(mapping["snapshot_id"]),  # type: ignore[index]
    )


_PROJECTION_UPSERT = text(
    """
    INSERT INTO raybet_matches (
        raybet_match_id, tournament, team_one, team_two, scheduled_at, best_of,
        status, live_url, raw_json, updated_at
    ) VALUES (
        :raybet_match_id, :tournament, :team_one, :team_two, :scheduled_at,
        :best_of, :status, NULL, :raw_json, :updated_at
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
