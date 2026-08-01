from __future__ import annotations

from sqlalchemy import text

from app.domain.teams import Team
from app.infrastructure.database.session import SessionFactory


class TeamRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def list(self, *, limit: int = 100, offset: int = 0) -> tuple[Team, ...]:
        statement = text(
            """
            SELECT team_id, name, tag, logo_url
            FROM teams
            ORDER BY team_id
            LIMIT :limit OFFSET :offset
            """
        )
        with self._session_factory() as session:
            rows = session.execute(
                statement, {"limit": limit, "offset": offset}
            ).mappings()
            return tuple(
                Team(
                    team_id=int(row["team_id"]),
                    name=row["name"],
                    tag=row["tag"],
                    logo_url=row["logo_url"],
                )
                for row in rows
            )
