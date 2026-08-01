from __future__ import annotations

from datetime import datetime

from sqlalchemy import text

from app.domain.draft import DraftSlot, DraftVersion
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class DraftRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def save(
        self,
        *,
        match_id: str,
        map_number: int,
        slots: tuple[DraftSlot, ...],
        is_locked: bool,
        actor: str,
        created_at: datetime,
    ) -> DraftVersion:
        candidate = DraftVersion(
            raybet_match_id=match_id,
            map_number=map_number,
            version=1,
            slots=slots,
            source="manual",
            is_locked=is_locked,
            created_by=actor,
            created_at=created_at,
        )
        lock_key = f"live-draft:{match_id}:{map_number}"
        with session_scope(self._session_factory) as session:
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": lock_key},
            )
            version = int(
                session.execute(
                    text(
                        """
                        SELECT COALESCE(MAX(version), 0) + 1
                        FROM live_draft_mappings
                        WHERE raybet_match_id = :match_id
                          AND map_number = :map_number
                        """
                    ),
                    {"match_id": match_id, "map_number": map_number},
                ).scalar_one()
            )
            source = "manual" if version == 1 else "manual_correction"
            statement = text(
                """
                INSERT INTO live_draft_mappings (
                    raybet_match_id,
                    map_number,
                    version,
                    team_id,
                    side,
                    position,
                    hero_id,
                    player_id,
                    source,
                    is_locked,
                    created_by,
                    created_at
                ) VALUES (
                    :raybet_match_id,
                    :map_number,
                    :version,
                    :team_id,
                    :side,
                    :position,
                    :hero_id,
                    :player_id,
                    :source,
                    :is_locked,
                    :created_by,
                    :created_at
                )
                """
            )
            session.execute(
                statement,
                [
                    {
                        "raybet_match_id": match_id,
                        "map_number": map_number,
                        "version": version,
                        "team_id": slot.canonical_team_id,
                        "side": slot.side,
                        "position": slot.position,
                        "hero_id": slot.hero_id,
                        "player_id": slot.player_id,
                        "source": source,
                        "is_locked": int(is_locked),
                        "created_by": actor,
                        "created_at": created_at.isoformat(),
                    }
                    for slot in candidate.slots
                ],
            )
        return DraftVersion(
            raybet_match_id=match_id,
            map_number=map_number,
            version=version,
            slots=slots,
            source=source,
            is_locked=is_locked,
            created_by=actor,
            created_at=created_at,
        )

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        return self._latest(match_id, map_number, as_of=as_of, locked_only=False)

    def latest_locked(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        return self._latest(match_id, map_number, as_of=as_of, locked_only=True)

    def _latest(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime,
        locked_only: bool,
    ) -> DraftVersion | None:
        version_statement = text(
            """
            SELECT version
            FROM live_draft_mappings
            WHERE raybet_match_id = :match_id
              AND map_number = :map_number
              AND live_text_timestamp_utc(created_at) <= :as_of
              AND (:locked_only = false OR is_locked = 1)
            GROUP BY version
            HAVING COUNT(*) = 10
            ORDER BY version DESC
            LIMIT 1
            """
        )
        rows_statement = text(
            """
            SELECT
                team_id,
                side,
                position,
                hero_id,
                player_id,
                source,
                is_locked,
                created_by,
                live_text_timestamp_utc(created_at) AS created_at
            FROM live_draft_mappings
            WHERE raybet_match_id = :match_id
              AND map_number = :map_number
              AND version = :version
            ORDER BY CASE side WHEN 'radiant' THEN 0 ELSE 1 END, position
            """
        )
        with self._session_factory() as session:
            version = session.execute(
                version_statement,
                {
                    "match_id": match_id,
                    "map_number": map_number,
                    "as_of": as_of,
                    "locked_only": locked_only,
                },
            ).scalar_one_or_none()
            if version is None:
                return None
            rows = tuple(
                session.execute(
                    rows_statement,
                    {
                        "match_id": match_id,
                        "map_number": map_number,
                        "version": version,
                    },
                ).mappings()
            )
        first = rows[0]
        return DraftVersion(
            raybet_match_id=match_id,
            map_number=map_number,
            version=int(version),
            slots=tuple(
                DraftSlot(
                    canonical_team_id=int(row["team_id"]),
                    side=str(row["side"]),
                    position=int(row["position"]),
                    hero_id=int(row["hero_id"]),
                    player_id=(
                        int(row["player_id"])
                        if row["player_id"] is not None
                        else None
                    ),
                )
                for row in rows
            ),
            source=str(first["source"]),
            is_locked=bool(first["is_locked"]),
            created_by=str(first["created_by"]),
            created_at=utc_datetime(first["created_at"], column="created_at"),
        )
