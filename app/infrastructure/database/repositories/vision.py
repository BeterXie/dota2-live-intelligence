from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from sqlalchemy import text

from app.domain.vision import VisionObservation, VisionRecognizedState
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class VisionObservationRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def record(self, observation: VisionObservation) -> VisionObservation:
        statement = text(
            """
            INSERT INTO vision_observations_v2 (
                raybet_match_id, map_number, game_time_seconds,
                radiant_networth, dire_networth, radiant_kills, dire_kills,
                is_paused, confidence, acceptance, frame_sha256, captured_at,
                networth_advantage_side, networth_advantage_min,
                networth_advantage_max
            ) VALUES (
                :match_id, :map_number, :game_time_seconds,
                :radiant_networth, :dire_networth, :radiant_kills, :dire_kills,
                :is_paused, :confidence, :acceptance, :frame_sha256, :captured_at,
                :networth_advantage_side, :networth_advantage_min,
                :networth_advantage_max
            )
            ON CONFLICT (raybet_match_id, map_number, captured_at) DO NOTHING
            RETURNING observation_id
            """
        )
        values = {
            "match_id": observation.raybet_match_id,
            "map_number": observation.map_number,
            "game_time_seconds": observation.state.game_time_seconds,
            "radiant_networth": observation.state.radiant_networth,
            "dire_networth": observation.state.dire_networth,
            "radiant_kills": observation.state.radiant_kills,
            "dire_kills": observation.state.dire_kills,
            "is_paused": observation.state.is_paused,
            "confidence": observation.state.confidence,
            "acceptance": observation.acceptance,
            "frame_sha256": observation.frame_sha256,
            "captured_at": observation.captured_at,
            "networth_advantage_side": observation.state.networth_advantage_side,
            "networth_advantage_min": observation.state.networth_advantage_min,
            "networth_advantage_max": observation.state.networth_advantage_max,
        }
        with session_scope(self._session_factory) as session:
            inserted_id = session.execute(statement, values).scalar_one_or_none()
            if inserted_id is None:
                inserted_id = session.execute(
                    text(
                        """
                        SELECT observation_id FROM vision_observations_v2
                        WHERE raybet_match_id = :match_id
                          AND map_number = :map_number
                          AND captured_at = :captured_at
                          AND game_time_seconds = :game_time_seconds
                          AND radiant_networth IS NOT DISTINCT FROM
                              :radiant_networth
                          AND dire_networth IS NOT DISTINCT FROM :dire_networth
                          AND radiant_kills IS NOT DISTINCT FROM :radiant_kills
                          AND dire_kills IS NOT DISTINCT FROM :dire_kills
                          AND is_paused IS NOT DISTINCT FROM :is_paused
                          AND confidence = :confidence
                          AND acceptance = :acceptance
                          AND frame_sha256 = :frame_sha256
                          AND networth_advantage_side IS NOT DISTINCT FROM
                              :networth_advantage_side
                          AND networth_advantage_min IS NOT DISTINCT FROM
                              :networth_advantage_min
                          AND networth_advantage_max IS NOT DISTINCT FROM
                              :networth_advantage_max
                        """
                    ),
                    values,
                ).scalar_one_or_none()
            if inserted_id is None:
                raise RuntimeError("vision.observation_conflict")
            observation_id = int(inserted_id)
        return replace(observation, observation_id=observation_id)

    def latest_accepted(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> VisionObservation | None:
        statement = text(
            """
            SELECT observation_id, raybet_match_id, map_number,
                   game_time_seconds, radiant_networth, dire_networth,
                   radiant_kills, dire_kills, is_paused, confidence,
                   acceptance, frame_sha256, captured_at
            FROM vision_observations_v2
            WHERE raybet_match_id = :match_id
              AND map_number = :map_number
              AND acceptance = 'accepted'
              AND captured_at <= :as_of
            ORDER BY captured_at DESC, observation_id DESC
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
        return VisionObservation(
            observation_id=int(row["observation_id"]),
            raybet_match_id=str(row["raybet_match_id"]),
            map_number=int(row["map_number"]),
            state=VisionRecognizedState(
                game_time_seconds=int(row["game_time_seconds"]),
                radiant_networth=int(row["radiant_networth"]),
                dire_networth=int(row["dire_networth"]),
                radiant_kills=(
                    int(row["radiant_kills"])
                    if row["radiant_kills"] is not None
                    else None
                ),
                dire_kills=(
                    int(row["dire_kills"]) if row["dire_kills"] is not None else None
                ),
                is_paused=(
                    bool(row["is_paused"]) if row["is_paused"] is not None else None
                ),
                confidence=float(row["confidence"]),
            ),
            acceptance="accepted",
            frame_sha256=str(row["frame_sha256"]),
            captured_at=utc_datetime(row["captured_at"], column="captured_at"),
        )
