from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Team:
    team_id: int
    name: str | None
    tag: str | None
    logo_url: str | None
