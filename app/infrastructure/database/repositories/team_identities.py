from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime

from sqlalchemy import bindparam, text

from app.domain.teams import ProviderTeamIdentity, ProviderTeamPair
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class TeamIdentityRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def record(
        self, identity: ProviderTeamIdentity, *, created_by: str
    ) -> ProviderTeamIdentity:
        if identity.mapping_id is not None:
            raise ValueError("team_identity.mapping_id_must_be_unset")
        if not created_by.strip():
            raise ValueError("team_identity.created_by_required")
        payload = {
            "canonical_team_id": identity.canonical_team_id,
            "raybet_team_id": identity.raybet_team_id,
            "opendota_team_id": identity.opendota_team_id,
            "stratz_team_id": identity.stratz_team_id,
            "source": identity.source,
            "created_by": created_by,
            "observed_at": identity.observed_at.isoformat(),
        }
        input_hash = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with session_scope(self._session_factory) as session:
            canonical_exists = bool(
                session.execute(
                    text("SELECT 1 FROM teams WHERE team_id = :team_id"),
                    {"team_id": identity.canonical_team_id},
                ).scalar_one_or_none()
            )
            if not canonical_exists:
                raise ValueError("team_identity.canonical_team_missing")
            mapping_id = session.execute(
                text(
                    """
                    INSERT INTO team_identity_mappings_v2 (
                        canonical_team_id, raybet_team_id, opendota_team_id,
                        stratz_team_id, source, created_by, input_hash, observed_at
                    ) VALUES (
                        :canonical_team_id, :raybet_team_id, :opendota_team_id,
                        :stratz_team_id, :source, :created_by, :input_hash,
                        :observed_at
                    )
                    ON CONFLICT (input_hash) DO NOTHING
                    RETURNING mapping_id
                    """
                ),
                {**payload, "input_hash": input_hash},
            ).scalar_one_or_none()
            if mapping_id is None:
                mapping_id = session.execute(
                    text(
                        """
                        SELECT mapping_id FROM team_identity_mappings_v2
                        WHERE input_hash = :input_hash
                        """
                    ),
                    {"input_hash": input_hash},
                ).scalar_one()
        return replace(identity, mapping_id=int(mapping_id))

    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair | None:
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if raybet_team_one_id <= 0 or raybet_team_two_id <= 0:
            raise ValueError("team_identity.raybet_team_id_invalid")
        if raybet_team_one_id == raybet_team_two_id:
            raise ValueError("team_identity.raybet_team_id_conflict")
        statement = text(
            """
            SELECT DISTINCT ON (raybet_team_id)
                mapping_id, canonical_team_id, raybet_team_id,
                opendota_team_id, stratz_team_id, source, observed_at
            FROM team_identity_mappings_v2
            WHERE raybet_team_id IN :raybet_team_ids
              AND observed_at <= :as_of
            ORDER BY raybet_team_id, observed_at DESC, mapping_id DESC
            """
        ).bindparams(bindparam("raybet_team_ids", expanding=True))
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    statement,
                    {
                        "raybet_team_ids": (
                            raybet_team_one_id,
                            raybet_team_two_id,
                        ),
                        "as_of": as_of,
                    },
                ).mappings()
            )
        by_raybet = {
            int(row["raybet_team_id"]): _identity(row) for row in rows
        }
        if set(by_raybet) != {raybet_team_one_id, raybet_team_two_id}:
            return None
        return ProviderTeamPair(
            by_raybet[raybet_team_one_id], by_raybet[raybet_team_two_id]
        )


def _identity(row: object) -> ProviderTeamIdentity:
    mapping = row
    return ProviderTeamIdentity(
        mapping_id=int(mapping["mapping_id"]),  # type: ignore[index]
        canonical_team_id=int(mapping["canonical_team_id"]),  # type: ignore[index]
        raybet_team_id=int(mapping["raybet_team_id"]),  # type: ignore[index]
        opendota_team_id=(
            int(mapping["opendota_team_id"])  # type: ignore[index]
            if mapping["opendota_team_id"] is not None  # type: ignore[index]
            else None
        ),
        stratz_team_id=(
            int(mapping["stratz_team_id"])  # type: ignore[index]
            if mapping["stratz_team_id"] is not None  # type: ignore[index]
            else None
        ),
        source=str(mapping["source"]),  # type: ignore[index]
        observed_at=utc_datetime(
            mapping["observed_at"], column="observed_at"  # type: ignore[index]
        ),
    )
