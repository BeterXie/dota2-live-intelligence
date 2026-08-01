from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text

from app.domain.live_state import GameStateSnapshot
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class GameStateRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def append_manual(self, snapshot: GameStateSnapshot) -> GameStateSnapshot:
        statement = text(
            """
            INSERT INTO live_game_snapshots (
                raybet_match_id, map_number, game_time_seconds,
                radiant_networth, dire_networth, networth_lead,
                radiant_kills, dire_kills, vision_confidence,
                screenshot_path, source, captured_at, created_by, created_at
            ) VALUES (
                :match_id, :map_number, :game_time_seconds,
                :radiant_networth, :dire_networth, :networth_lead,
                :radiant_kills, :dire_kills, 1.0,
                NULL, 'manual_correction', :captured_at, :created_by, :created_at
            )
            RETURNING snapshot_id
            """
        )
        with session_scope(self._session_factory) as session:
            snapshot_id = int(
                session.execute(
                    statement,
                    {
                        "match_id": snapshot.raybet_match_id,
                        "map_number": snapshot.map_number,
                        "game_time_seconds": snapshot.game_time_seconds,
                        "radiant_networth": snapshot.radiant_networth,
                        "dire_networth": snapshot.dire_networth,
                        "networth_lead": snapshot.networth_lead,
                        "radiant_kills": snapshot.radiant_kills,
                        "dire_kills": snapshot.dire_kills,
                        "captured_at": snapshot.captured_at.isoformat(),
                        "created_by": snapshot.created_by,
                        "created_at": datetime.now(UTC).isoformat(),
                    },
                ).scalar_one()
            )
        return GameStateSnapshot(
            snapshot_id=snapshot_id,
            raybet_match_id=snapshot.raybet_match_id,
            map_number=snapshot.map_number,
            game_time_seconds=snapshot.game_time_seconds,
            radiant_networth=snapshot.radiant_networth,
            dire_networth=snapshot.dire_networth,
            radiant_kills=snapshot.radiant_kills,
            dire_kills=snapshot.dire_kills,
            source="manual_correction",
            confidence=1.0,
            captured_at=snapshot.captured_at,
            created_by=snapshot.created_by,
        )

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None:
        statement = text(
            """
            SELECT snapshot_id, raybet_match_id, map_number, game_time_seconds,
                   radiant_networth, dire_networth, radiant_kills, dire_kills,
                   source, vision_confidence,
                   live_text_timestamp_utc(captured_at) AS captured_at,
                   created_by
            FROM live_game_snapshots
            WHERE raybet_match_id = :match_id AND map_number = :map_number
              AND live_text_timestamp_utc(captured_at) <= :as_of
            ORDER BY CASE source WHEN 'manual_correction' THEN 0 ELSE 1 END,
                     live_text_timestamp_utc(captured_at) DESC, snapshot_id DESC
            LIMIT 1
            """
        )
        with self._session_factory() as session:
            row = (
                session.execute(
                    statement,
                    {"match_id": match_id, "map_number": map_number, "as_of": as_of},
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        return GameStateSnapshot(
            snapshot_id=int(row["snapshot_id"]),
            raybet_match_id=str(row["raybet_match_id"]),
            map_number=int(row["map_number"]),
            game_time_seconds=int(row["game_time_seconds"]),
            radiant_networth=int(row["radiant_networth"]),
            dire_networth=int(row["dire_networth"]),
            radiant_kills=(
                int(row["radiant_kills"]) if row["radiant_kills"] is not None else None
            ),
            dire_kills=(
                int(row["dire_kills"]) if row["dire_kills"] is not None else None
            ),
            source=str(row["source"]),
            confidence=float(row["vision_confidence"]),
            captured_at=utc_datetime(row["captured_at"], column="captured_at"),
            created_by=(
                str(row["created_by"]) if row["created_by"] is not None else None
            ),
        )

    def latest_manual(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None:
        statement = text(
            """
            SELECT snapshot_id, raybet_match_id, map_number, game_time_seconds,
                   radiant_networth, dire_networth, radiant_kills, dire_kills,
                   source, vision_confidence,
                   live_text_timestamp_utc(captured_at) AS captured_at,
                   created_by
            FROM live_game_snapshots
            WHERE raybet_match_id = :match_id AND map_number = :map_number
              AND source = 'manual_correction'
              AND live_text_timestamp_utc(captured_at) <= :as_of
            ORDER BY live_text_timestamp_utc(captured_at) DESC, snapshot_id DESC
            LIMIT 1
            """
        )
        with self._session_factory() as session:
            row = (
                session.execute(
                    statement,
                    {"match_id": match_id, "map_number": map_number, "as_of": as_of},
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        return GameStateSnapshot(
            snapshot_id=int(row["snapshot_id"]),
            raybet_match_id=str(row["raybet_match_id"]),
            map_number=int(row["map_number"]),
            game_time_seconds=int(row["game_time_seconds"]),
            radiant_networth=int(row["radiant_networth"]),
            dire_networth=int(row["dire_networth"]),
            radiant_kills=(
                int(row["radiant_kills"]) if row["radiant_kills"] is not None else None
            ),
            dire_kills=(
                int(row["dire_kills"]) if row["dire_kills"] is not None else None
            ),
            source=str(row["source"]),
            confidence=float(row["vision_confidence"]),
            captured_at=utc_datetime(row["captured_at"], column="captured_at"),
            created_by=(
                str(row["created_by"]) if row["created_by"] is not None else None
            ),
        )
