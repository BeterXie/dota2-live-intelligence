from __future__ import annotations

from sqlalchemy import text

from app.domain.heroes import Hero
from app.infrastructure.database.session import SessionFactory


class HeroRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def list(self, *, limit: int = 200, offset: int = 0) -> tuple[Hero, ...]:
        statement = text(
            """
            SELECT hero_id, localized_name, primary_attr, attack_type, roles,
                   hero_key
            FROM heroes
            ORDER BY localized_name NULLS LAST, hero_id
            LIMIT :limit OFFSET :offset
            """
        )
        with self._session_factory() as session:
            rows = session.execute(
                statement, {"limit": limit, "offset": offset}
            ).mappings()
            return tuple(
                Hero(
                    hero_id=int(row["hero_id"]),
                    localized_name=row["localized_name"],
                    primary_attr=row["primary_attr"],
                    attack_type=row["attack_type"],
                    roles=row["roles"],
                    hero_key=row["hero_key"],
                )
                for row in rows
            )
