from __future__ import annotations

from dataclasses import replace

from sqlalchemy import text

from app.domain.vision import VisionObservation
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
                is_paused, confidence, acceptance, frame_sha256, captured_at
            ) VALUES (
                :match_id, :map_number, :game_time_seconds,
                :radiant_networth, :dire_networth, :radiant_kills, :dire_kills,
                :is_paused, :confidence, :acceptance, :frame_sha256, :captured_at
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
                          AND radiant_networth = :radiant_networth
                          AND dire_networth = :dire_networth
                          AND radiant_kills IS NOT DISTINCT FROM :radiant_kills
                          AND dire_kills IS NOT DISTINCT FROM :dire_kills
                          AND is_paused IS NOT DISTINCT FROM :is_paused
                          AND confidence = :confidence
                          AND acceptance = :acceptance
                          AND frame_sha256 = :frame_sha256
                        """
                    ),
                    values,
                ).scalar_one_or_none()
            if inserted_id is None:
                raise RuntimeError("vision.observation_conflict")
            observation_id = int(inserted_id)
        return replace(observation, observation_id=observation_id)
