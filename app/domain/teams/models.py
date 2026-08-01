from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Team:
    team_id: int
    name: str | None
    tag: str | None
    logo_url: str | None


@dataclass(frozen=True, slots=True)
class ProviderTeamIdentity:
    mapping_id: int | None
    canonical_team_id: int
    raybet_team_id: int | None
    opendota_team_id: int | None
    stratz_team_id: int | None
    source: str
    observed_at: datetime

    def __post_init__(self) -> None:
        provider_ids = (
            self.raybet_team_id,
            self.opendota_team_id,
            self.stratz_team_id,
        )
        if self.canonical_team_id <= 0 or any(
            value is not None and value <= 0 for value in provider_ids
        ):
            raise ValueError("team_identity.provider_id_invalid")
        if all(value is None for value in provider_ids):
            raise ValueError("team_identity.provider_id_required")
        if not self.source.strip():
            raise ValueError("team_identity.source_required")
        if self.observed_at.utcoffset() is None:
            raise ValueError("team_identity.observed_at_naive")


@dataclass(frozen=True, slots=True)
class ProviderTeamPair:
    team_one: ProviderTeamIdentity
    team_two: ProviderTeamIdentity

    def __post_init__(self) -> None:
        if self.team_one.canonical_team_id == self.team_two.canonical_team_id:
            raise ValueError("team_identity.canonical_team_conflict")
        for field_name in (
            "raybet_team_id",
            "opendota_team_id",
            "stratz_team_id",
        ):
            first = getattr(self.team_one, field_name)
            second = getattr(self.team_two, field_name)
            if first is not None and first == second:
                raise ValueError(f"team_identity.{field_name}_conflict")
