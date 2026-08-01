from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, TypedDict

from sqlalchemy import bindparam, text

from app.domain.draft import DraftCandidatePlayer, TeamRosterCandidate
from app.infrastructure.database.session import SessionFactory


class RosterRepository:
    """Read the latest complete historical roster without mutating legacy facts."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def latest(
        self, canonical_team_id: int, *, as_of: datetime
    ) -> TeamRosterCandidate:
        if canonical_team_id <= 0:
            raise ValueError("draft_context.canonical_team_id_invalid")
        if as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        cutoff_epoch = int(as_of.timestamp())
        with self._session_factory() as session:
            team_name = session.execute(
                text("SELECT name FROM teams WHERE team_id = :team_id"),
                {"team_id": canonical_team_id},
            ).scalar_one_or_none()
            rows = tuple(
                session.execute(
                    text(
                        """
                        WITH recent_matches AS (
                            SELECT match_id, start_time
                            FROM matches
                            WHERE start_time < :cutoff_epoch
                              AND fetched_at <= :as_of
                              AND (
                                  radiant_team_id = :team_id
                                  OR dire_team_id = :team_id
                              )
                            ORDER BY start_time DESC, match_id DESC
                            LIMIT 12
                        )
                        SELECT recent.match_id, recent.start_time,
                               player.account_id, player.player_slot
                        FROM recent_matches AS recent
                        JOIN match_players AS player
                          ON player.match_id = recent.match_id
                        WHERE player.team_id = :team_id
                          AND player.account_id IS NOT NULL
                          AND player.player_slot IS NOT NULL
                        ORDER BY recent.start_time DESC, recent.match_id DESC,
                                 player.player_slot ASC
                        """
                    ),
                    {
                        "as_of": as_of,
                        "cutoff_epoch": cutoff_epoch,
                        "team_id": canonical_team_id,
                    },
                ).mappings()
            )
            roster_match_id, roster_rows = _complete_roster(rows)
            if roster_match_id is None:
                return TeamRosterCandidate(
                    canonical_team_id=canonical_team_id,
                    team_name=team_name,
                    roster_match_id=None,
                    players=(),
                )
            account_ids = tuple(int(row["account_id"]) for row in roster_rows)
            capabilities = session.execute(
                text(
                    """
                    SELECT
                        to_regclass('public.player_role_assignments') IS NOT NULL
                            AS has_roles,
                        to_regclass('public.player_map_facts') IS NOT NULL
                            AS has_names
                    """
                )
            ).mappings().one()
            roles = (
                _role_candidates(session, account_ids, as_of, cutoff_epoch)
                if capabilities["has_roles"]
                else {}
            )
            names = (
                _player_names(session, account_ids, as_of)
                if capabilities["has_names"]
                else {}
            )
        players = _assign_positions(roster_rows, roles, names)
        return TeamRosterCandidate(
            canonical_team_id=canonical_team_id,
            team_name=team_name,
            roster_match_id=roster_match_id,
            players=players,
        )


class _Candidate(TypedDict):
    player_id: int
    player_name: str | None
    player_slot: int
    position: int | None
    confidence: float
    position_source: str


def _complete_roster(
    rows: tuple[Any, ...],
) -> tuple[int | None, tuple[Any, ...]]:
    by_match: dict[int, list[Any]] = defaultdict(list)
    match_order: list[int] = []
    for row in rows:
        match_id = int(row["match_id"])
        if match_id not in by_match:
            match_order.append(match_id)
        by_match[match_id].append(row)
    for match_id in match_order:
        candidate = tuple(by_match[match_id])
        account_ids = tuple(int(row["account_id"]) for row in candidate)
        if len(candidate) == 5 and len(set(account_ids)) == 5:
            return match_id, candidate
    return None, ()


def _role_candidates(
    session: Any,
    account_ids: tuple[int, ...],
    as_of: datetime,
    cutoff_epoch: int,
) -> dict[int, tuple[int, float, str]]:
    statement = text(
        """
        SELECT DISTINCT ON (assignment.account_id)
            assignment.account_id, assignment.position,
            assignment.confidence, assignment.assignment_source
        FROM player_role_assignments AS assignment
        JOIN matches AS historical
          ON historical.match_id = assignment.match_id
        WHERE assignment.account_id IN :account_ids
          AND assignment.position BETWEEN 1 AND 5
          AND historical.start_time < :cutoff_epoch
          AND historical.fetched_at <= :as_of
          AND live_text_timestamp_utc(assignment.created_at) <= :as_of
          AND live_text_timestamp_utc(assignment.input_cutoff) <= :as_of
        ORDER BY assignment.account_id, historical.start_time DESC,
                 CASE assignment.purpose
                     WHEN 'expected_position' THEN 0 ELSE 1
                 END,
                 live_text_timestamp_utc(assignment.created_at) DESC,
                 assignment.assignment_id DESC
        """
    ).bindparams(bindparam("account_ids", expanding=True))
    rows = session.execute(
        statement,
        {
            "account_ids": account_ids,
            "as_of": as_of,
            "cutoff_epoch": cutoff_epoch,
        },
    ).mappings()
    return {
        int(row["account_id"]): (
            int(row["position"]),
            float(row["confidence"]),
            str(row["assignment_source"]),
        )
        for row in rows
    }


def _player_names(
    session: Any, account_ids: tuple[int, ...], as_of: datetime
) -> dict[int, str]:
    statement = text(
        """
        SELECT DISTINCT ON (account_id)
            account_id,
            COALESCE(
                NULLIF(facts_json::jsonb ->> 'name', ''),
                NULLIF(facts_json::jsonb ->> 'personaname', '')
            ) AS player_name
        FROM player_map_facts
        WHERE account_id IN :account_ids
          AND live_text_timestamp_utc(created_at) <= :as_of
        ORDER BY account_id, live_text_timestamp_utc(created_at) DESC,
                 fact_id DESC
        """
    ).bindparams(bindparam("account_ids", expanding=True))
    rows = session.execute(
        statement, {"account_ids": account_ids, "as_of": as_of}
    ).mappings()
    return {
        int(row["account_id"]): str(row["player_name"]).strip()
        for row in rows
        if row["player_name"] is not None and str(row["player_name"]).strip()
    }


def _assign_positions(
    roster_rows: tuple[Any, ...],
    roles: dict[int, tuple[int, float, str]],
    names: dict[int, str],
) -> tuple[DraftCandidatePlayer, ...]:
    candidates: list[_Candidate] = []
    for row in roster_rows:
        player_id = int(row["account_id"])
        role = roles.get(player_id)
        candidates.append(
            {
                "player_id": player_id,
                "player_name": names.get(player_id),
                "player_slot": int(row["player_slot"]),
                "position": role[0] if role is not None else None,
                "confidence": role[1] if role is not None else 0.0,
                "position_source": role[2] if role is not None else "roster_order",
            }
        )
    used_positions: set[int] = set()
    unresolved: list[_Candidate] = []
    for player in sorted(
        candidates,
        key=lambda value: (
            -value["confidence"],
            value["player_slot"],
        ),
    ):
        position = player["position"]
        if isinstance(position, int) and position not in used_positions:
            used_positions.add(position)
        else:
            player["position"] = None
            player["confidence"] = 0.0
            player["position_source"] = "roster_order"
            unresolved.append(player)
    available = iter(sorted(set(range(1, 6)) - used_positions))
    for player in sorted(unresolved, key=lambda value: value["player_slot"]):
        player["position"] = next(available)
    return tuple(
        sorted(
            (
                DraftCandidatePlayer(
                    player_id=player["player_id"],
                    player_name=player["player_name"],
                    position=player["position"] or 0,
                    confidence=player["confidence"],
                    position_source=player["position_source"],
                )
                for player in candidates
            ),
            key=lambda player: player.position,
        )
    )
