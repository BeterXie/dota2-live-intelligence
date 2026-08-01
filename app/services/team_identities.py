from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from app.domain.teams import ProviderTeamIdentity


class TeamIdentityWriter(Protocol):
    def record(
        self, identity: ProviderTeamIdentity, *, created_by: str
    ) -> ProviderTeamIdentity: ...


class TeamIdentityService:
    def __init__(self, repository: TeamIdentityWriter) -> None:
        self._repository = repository

    def record_manual(
        self,
        *,
        canonical_team_id: int,
        raybet_team_id: int | None,
        opendota_team_id: int | None,
        stratz_team_id: int | None,
        actor: str,
        observed_at: datetime | None = None,
    ) -> ProviderTeamIdentity:
        effective = observed_at or datetime.now(UTC)
        if effective.utcoffset() is None:
            raise ValueError("team_identity.observed_at_naive")
        return self._repository.record(
            ProviderTeamIdentity(
                mapping_id=None,
                canonical_team_id=canonical_team_id,
                raybet_team_id=raybet_team_id,
                opendota_team_id=opendota_team_id,
                stratz_team_id=stratz_team_id,
                source="manual",
                observed_at=effective.astimezone(UTC),
            ),
            created_by=actor,
        )
