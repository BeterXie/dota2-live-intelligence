from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Hero:
    hero_id: int
    localized_name: str | None
    primary_attr: str | None
    attack_type: str | None
    roles: str | None
    hero_key: str | None = None
