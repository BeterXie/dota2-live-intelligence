from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.draft import DraftVersion
from app.domain.matches import MatchSummary
from app.domain.postmatch import (
    CoreMapResult,
    OpenDotaIdentity,
    OpenDotaMatchObservation,
    PostmatchResult,
    ReplayDetail,
    ReplayRecommendation,
    StrategyEvaluation,
)
from app.domain.teams import ProviderTeamPair
from app.infrastructure.database.repositories._mapping import utc_datetime
from app.infrastructure.database.session import SessionFactory, session_scope


class PostmatchRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def pending_candidates(self, *, limit: int) -> tuple[tuple[str, int], ...]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    """
                    SELECT recommendation.raybet_match_id, recommendation.map_number
                    FROM strategy_recommendations_v2 AS recommendation
                    LEFT JOIN strategy_evaluations_v2 AS evaluation
                      ON evaluation.recommendation_id = recommendation.recommendation_id
                    WHERE evaluation.recommendation_id IS NULL
                    GROUP BY recommendation.raybet_match_id, recommendation.map_number
                    ORDER BY MIN(recommendation.decided_at),
                             recommendation.raybet_match_id
                    LIMIT :limit
                    """
                ),
                {"limit": limit},
            ).mappings()
            return tuple(
                (str(row["raybet_match_id"]), int(row["map_number"])) for row in rows
            )

    def resolve_opendota_identity(
        self, match: MatchSummary, teams: ProviderTeamPair
    ) -> OpenDotaIdentity | None:
        if match.tournament is None:
            return None
        team_one = teams.team_one.opendota_team_id
        team_two = teams.team_two.opendota_team_id
        with self._session_factory() as session:
            league = _unique_league_id(session, match.tournament)
        if None in {team_one, team_two, league} or team_one == team_two:
            return None
        return OpenDotaIdentity(
            _required_int(team_one),
            _required_int(team_two),
            _required_int(league),
        )

    def insert_core_match(self, observation: OpenDotaMatchObservation) -> CoreMapResult:
        with session_scope(self._session_factory) as session:
            session.execute(
                text("SELECT pg_advisory_xact_lock(:match_id)"),
                {"match_id": observation.match_id},
            )
            existing = (
                session.execute(
                    text(
                        """
                        SELECT radiant_team_id, dire_team_id, leagueid, start_time,
                               radiant_win, duration, radiant_score, dire_score
                        FROM matches WHERE match_id=:match_id
                        """
                    ),
                    {"match_id": observation.match_id},
                )
                .mappings()
                .one_or_none()
            )
            expected = (
                observation.radiant_team_id,
                observation.dire_team_id,
                observation.league_id,
                observation.start_time,
                observation.radiant_win,
                observation.duration_seconds,
                observation.radiant_kills,
                observation.dire_kills,
            )
            if existing is None:
                session.execute(
                    text(
                        """
                        INSERT INTO matches (
                            match_id, radiant_team_id, dire_team_id, leagueid,
                            start_time, radiant_win, duration, radiant_score,
                            dire_score, fetched_at
                        ) VALUES (
                            :match_id, :radiant_team_id, :dire_team_id, :leagueid,
                            :start_time, :radiant_win, :duration, :radiant_score,
                            :dire_score, :fetched_at
                        )
                        """
                    ),
                    {
                        "match_id": observation.match_id,
                        "radiant_team_id": observation.radiant_team_id,
                        "dire_team_id": observation.dire_team_id,
                        "leagueid": observation.league_id,
                        "start_time": observation.start_time,
                        "radiant_win": observation.radiant_win,
                        "duration": observation.duration_seconds,
                        "radiant_score": observation.radiant_kills,
                        "dire_score": observation.dire_kills,
                        "fetched_at": observation.observed_at,
                    },
                )
            else:
                stored = tuple(
                    existing[key]
                    for key in (
                        "radiant_team_id",
                        "dire_team_id",
                        "leagueid",
                        "start_time",
                        "radiant_win",
                        "duration",
                        "radiant_score",
                        "dire_score",
                    )
                )
                if stored != expected:
                    raise ValueError("postmatch.opendota_stored_identity_conflict")
            player_rows = tuple(
                session.execute(
                    text(
                        """
                        SELECT hero_id, is_radiant FROM match_players
                        WHERE match_id=:match_id
                        """
                    ),
                    {"match_id": observation.match_id},
                ).mappings()
            )
            if not player_rows:
                session.execute(
                    text(
                        """
                        INSERT INTO match_players (match_id, hero_id, is_radiant)
                        VALUES (:match_id, :hero_id, :is_radiant)
                        """
                    ),
                    [
                        {
                            "match_id": observation.match_id,
                            "hero_id": hero,
                            "is_radiant": side,
                        }
                        for side, heroes in (
                            (True, observation.radiant_heroes),
                            (False, observation.dire_heroes),
                        )
                        for hero in heroes
                    ],
                )
            else:
                radiant = {
                    int(row["hero_id"])
                    for row in player_rows
                    if row["is_radiant"] is True
                }
                dire = {
                    int(row["hero_id"])
                    for row in player_rows
                    if row["is_radiant"] is False
                }
                if radiant != set(observation.radiant_heroes) or dire != set(
                    observation.dire_heroes
                ):
                    raise ValueError("postmatch.opendota_stored_draft_conflict")
        return CoreMapResult(
            observation.match_id,
            "radiant" if observation.radiant_win else "dire",
            observation.duration_seconds,
            observation.radiant_kills,
            observation.dire_kills,
            observation.observed_at,
            observation.evidence_hash,
        )

    def find_exact_core_result(
        self,
        match: MatchSummary,
        draft: DraftVersion,
        teams: ProviderTeamPair,
    ) -> CoreMapResult | None:
        if match.scheduled_at is None or match.tournament is None:
            return None
        radiant_heroes = {
            slot.hero_id for slot in draft.slots if slot.side == "radiant"
        }
        dire_heroes = {slot.hero_id for slot in draft.slots if slot.side == "dire"}
        radiant_team = next(
            iter(
                {
                    slot.canonical_team_id
                    for slot in draft.slots
                    if slot.side == "radiant"
                }
            )
        )
        if radiant_team == teams.team_one.canonical_team_id:
            expected_team_ids = (
                teams.team_one.opendota_team_id,
                teams.team_two.opendota_team_id,
            )
        elif radiant_team == teams.team_two.canonical_team_id:
            expected_team_ids = (
                teams.team_two.opendota_team_id,
                teams.team_one.opendota_team_id,
            )
        else:
            return None
        if None in expected_team_ids:
            return None
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    text(
                        """
                        SELECT match.match_id, match.radiant_team_id,
                               match.dire_team_id, match.leagueid, match.start_time,
                               match.radiant_win, match.duration,
                               match.radiant_score, match.dire_score, match.fetched_at,
                               league.name AS league_name,
                               array_agg(player.hero_id)
                                 FILTER (WHERE player.is_radiant) AS radiant_heroes,
                               array_agg(player.hero_id)
                                 FILTER (WHERE NOT player.is_radiant) AS dire_heroes
                        FROM matches AS match
                        JOIN match_players AS player ON player.match_id = match.match_id
                        LEFT JOIN leagues AS league ON league.leagueid = match.leagueid
                        WHERE match.start_time BETWEEN :start_min AND :start_max
                          AND match.radiant_team_id = :radiant_team_id
                          AND match.dire_team_id = :dire_team_id
                          AND match.radiant_win IS NOT NULL
                        GROUP BY match.match_id, league.name
                        HAVING COUNT(DISTINCT player.hero_id) = 10
                        """
                    ),
                    {
                        "start_min": int(match.scheduled_at.timestamp()) - 21600,
                        "start_max": int(match.scheduled_at.timestamp()) + 21600,
                        "radiant_team_id": expected_team_ids[0],
                        "dire_team_id": expected_team_ids[1],
                    },
                ).mappings()
            )
        exact = [
            row
            for row in rows
            if _name(row["league_name"]) == _name(match.tournament)
            and set(row["radiant_heroes"] or ()) == radiant_heroes
            and set(row["dire_heroes"] or ()) == dire_heroes
        ]
        if len(exact) > 1:
            raise ValueError("postmatch.opendota_identity_ambiguous")
        if not exact:
            return None
        row = exact[0]
        dota_match_id = _required_int(row["match_id"])
        radiant_win = bool(row["radiant_win"])
        duration = _required_int(row["duration"])
        radiant_score = _required_int(row["radiant_score"])
        dire_score = _required_int(row["dire_score"])
        facts = {
            "schema": "dli_opendota_result_v1",
            "match_id": dota_match_id,
            "radiant_team_id": _required_int(row["radiant_team_id"]),
            "dire_team_id": _required_int(row["dire_team_id"]),
            "leagueid": _required_int(row["leagueid"]),
            "start_time": _required_int(row["start_time"]),
            "radiant_win": radiant_win,
            "duration": duration,
            "radiant_score": radiant_score,
            "dire_score": dire_score,
            "radiant_heroes": sorted(radiant_heroes),
            "dire_heroes": sorted(dire_heroes),
        }
        digest = hashlib.sha256(
            json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return CoreMapResult(
            dota_match_id=dota_match_id,
            winner_side="radiant" if radiant_win else "dire",
            duration_seconds=duration,
            radiant_kills=radiant_score,
            dire_kills=dire_score,
            observed_at=utc_datetime(row["fetched_at"], column="fetched_at"),
            evidence_hash=digest,
        )

    def record(self, result: PostmatchResult) -> PostmatchResult:
        values = _result_values(result)
        with session_scope(self._session_factory) as session:
            result_id = session.execute(
                text(
                    """
                    INSERT INTO postmatch_results_v2 (
                        raybet_match_id, map_number, draft_version, status,
                        winner_side, raybet_winner_side, opendota_winner_side,
                        dota_match_id, duration_seconds, radiant_kills, dire_kills,
                        blockers_json, raybet_evidence_hash, opendota_evidence_hash,
                        input_hash, observed_at
                    ) VALUES (
                        :match_id, :map_number, :draft_version, :status,
                        :winner_side, :raybet_winner_side, :opendota_winner_side,
                        :dota_match_id, :duration_seconds, :radiant_kills, :dire_kills,
                        CAST(:blockers AS jsonb), :raybet_hash, :opendota_hash,
                        :input_hash, :observed_at
                    )
                    ON CONFLICT (raybet_match_id, map_number, input_hash) DO NOTHING
                    RETURNING result_id
                    """
                ),
                values,
            ).scalar_one_or_none()
            if result_id is None:
                result_id = session.execute(
                    text(
                        """
                        SELECT result_id FROM postmatch_results_v2
                        WHERE raybet_match_id=:match_id
                          AND map_number=:map_number
                          AND input_hash=:input_hash
                        """
                    ),
                    values,
                ).scalar_one()
        return replace(result, result_id=int(result_id))

    def evaluate(self, result: PostmatchResult, *, evaluated_at: datetime) -> int:
        if (
            result.result_id is None
            or result.status != "confirmed"
            or result.dota_match_id is None
            or result.winner_side is None
        ):
            return 0
        with session_scope(self._session_factory) as session:
            rows = session.execute(
                text(
                    """
                    INSERT INTO strategy_evaluations_v2 (
                        recommendation_id, result_id, dota_match_id,
                        final_winner_side, recommendation_correct, result_json,
                        evaluated_at
                    )
                    SELECT recommendation_id, :result_id, :dota_match_id,
                           :winner_side,
                           CASE WHEN recommended_side IS NULL THEN NULL
                                ELSE recommended_side = :winner_side END,
                           CAST(:result_json AS jsonb), :evaluated_at
                    FROM strategy_recommendations_v2
                    WHERE raybet_match_id = :match_id
                      AND map_number = :map_number
                      AND decided_at <= :observed_at
                    ON CONFLICT (recommendation_id) DO NOTHING
                    RETURNING evaluation_id
                    """
                ),
                {
                    "result_id": result.result_id,
                    "dota_match_id": result.dota_match_id,
                    "winner_side": result.winner_side,
                    "result_json": json.dumps(
                        {
                            "result_id": result.result_id,
                            "input_hash": result.input_hash,
                        },
                        separators=(",", ":"),
                    ),
                    "evaluated_at": evaluated_at,
                    "match_id": result.raybet_match_id,
                    "map_number": result.map_number,
                    "observed_at": result.observed_at,
                },
            ).scalars()
            return len(tuple(rows))

    def latest(self, match_id: str, map_number: int) -> PostmatchResult | None:
        with self._session_factory() as session:
            row = (
                session.execute(
                    text(
                        """
                        SELECT * FROM postmatch_results_v2
                        WHERE raybet_match_id=:match_id AND map_number=:map_number
                        ORDER BY observed_at DESC, result_id DESC LIMIT 1
                        """
                    ),
                    {"match_id": match_id, "map_number": map_number},
                )
                .mappings()
                .one_or_none()
            )
        return _result(cast(Mapping[str, object], row)) if row is not None else None

    def list_confirmed(self, *, limit: int, offset: int) -> tuple[PostmatchResult, ...]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    """
                    SELECT DISTINCT ON (raybet_match_id, map_number) *
                    FROM postmatch_results_v2 WHERE status='confirmed'
                    ORDER BY raybet_match_id, map_number, observed_at DESC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {"limit": limit, "offset": offset},
            ).mappings()
            return tuple(_result(cast(Mapping[str, object], row)) for row in rows)

    def replay(self, match_id: str, map_number: int) -> ReplayDetail | None:
        result = self.latest(match_id, map_number)
        if result is None or result.status != "confirmed":
            return None
        with self._session_factory() as session:
            rows = tuple(
                session.execute(
                    text("""
                SELECT recommendation.recommendation_id, recommendation.action,
                       recommendation.recommended_side, recommendation.confidence,
                       recommendation.risk_level, recommendation.reasons_json,
                       recommendation.warnings_json, recommendation.decided_at,
                       evaluation.evaluation_id, evaluation.result_id,
                       evaluation.dota_match_id, evaluation.final_winner_side,
                       evaluation.recommendation_correct, evaluation.evaluated_at
                FROM strategy_recommendations_v2 AS recommendation
                LEFT JOIN strategy_evaluations_v2 AS evaluation
                  ON evaluation.recommendation_id=recommendation.recommendation_id
                WHERE recommendation.raybet_match_id=:match_id
                  AND recommendation.map_number=:map_number
                ORDER BY recommendation.decided_at
            """),
                    {"match_id": match_id, "map_number": map_number},
                ).mappings()
            )
        return ReplayDetail(
            result,
            tuple(
                _replay_recommendation(cast(Mapping[str, object], row)) for row in rows
            ),
        )


def _name(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


def _unique_team_id(session: Session, name: str | None) -> int | None:
    rows = tuple(
        session.execute(
            text(
                """
                SELECT team_id FROM teams
                WHERE lower(regexp_replace(trim(name), '\\s+', ' ', 'g')) = :name
                """
            ),
            {"name": _name(name)},
        ).scalars()
    )
    return int(rows[0]) if len(rows) == 1 else None


def _unique_league_id(session: Session, name: str) -> int | None:
    rows = tuple(
        session.execute(
            text(
                """
                SELECT leagueid FROM leagues
                WHERE lower(regexp_replace(trim(name), '\\s+', ' ', 'g')) = :name
                """
            ),
            {"name": _name(name)},
        ).scalars()
    )
    return int(rows[0]) if len(rows) == 1 else None


def _result_values(result: PostmatchResult) -> dict[str, object]:
    return {
        "match_id": result.raybet_match_id,
        "map_number": result.map_number,
        "draft_version": result.draft_version,
        "status": result.status,
        "winner_side": result.winner_side,
        "raybet_winner_side": result.raybet_winner_side,
        "opendota_winner_side": result.opendota_winner_side,
        "dota_match_id": result.dota_match_id,
        "duration_seconds": result.duration_seconds,
        "radiant_kills": result.radiant_kills,
        "dire_kills": result.dire_kills,
        "blockers": json.dumps(result.blockers),
        "raybet_hash": result.raybet_evidence_hash,
        "opendota_hash": result.opendota_evidence_hash,
        "input_hash": result.input_hash,
        "observed_at": result.observed_at,
    }


def _result(row: Mapping[str, object]) -> PostmatchResult:
    blockers = row["blockers_json"]
    return PostmatchResult(
        _required_int(row["result_id"]),
        str(row["raybet_match_id"]),
        _required_int(row["map_number"]),
        _required_int(row["draft_version"]),
        cast(Literal["pending", "confirmed", "conflict"], row["status"]),
        cast(Literal["radiant", "dire"] | None, row["winner_side"]),
        cast(Literal["radiant", "dire"] | None, row["raybet_winner_side"]),
        cast(Literal["radiant", "dire"] | None, row["opendota_winner_side"]),
        _required_int(row["dota_match_id"])
        if row["dota_match_id"] is not None
        else None,
        _required_int(row["duration_seconds"])
        if row["duration_seconds"] is not None
        else None,
        _required_int(row["radiant_kills"])
        if row["radiant_kills"] is not None
        else None,
        _required_int(row["dire_kills"]) if row["dire_kills"] is not None else None,
        tuple(str(value) for value in blockers) if isinstance(blockers, list) else (),
        str(row["raybet_evidence_hash"]),
        str(row["opendota_evidence_hash"])
        if row["opendota_evidence_hash"] is not None
        else None,
        str(row["input_hash"]),
        utc_datetime(row["observed_at"], column="observed_at"),
    )


def _replay_recommendation(row: Mapping[str, object]) -> ReplayRecommendation:
    evaluation = None
    if row["evaluation_id"] is not None:
        evaluation = StrategyEvaluation(
            _required_int(row["evaluation_id"]),
            _required_int(row["recommendation_id"]),
            _required_int(row["result_id"]),
            _required_int(row["dota_match_id"]),
            cast(Literal["radiant", "dire"], row["final_winner_side"]),
            bool(row["recommendation_correct"])
            if row["recommendation_correct"] is not None
            else None,
            utc_datetime(row["evaluated_at"], column="evaluated_at"),
        )
    reasons, warnings = row["reasons_json"], row["warnings_json"]
    return ReplayRecommendation(
        _required_int(row["recommendation_id"]),
        str(row["action"]),
        cast(Literal["radiant", "dire"] | None, row["recommended_side"]),
        _required_float(row["confidence"]),
        str(row["risk_level"]),
        tuple(str(value) for value in reasons) if isinstance(reasons, list) else (),
        tuple(str(value) for value in warnings) if isinstance(warnings, list) else (),
        utc_datetime(row["decided_at"], column="decided_at"),
        evaluation,
    )


def _required_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("postmatch.stored_numeric_value_invalid")
    return int(value)


def _required_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("postmatch.stored_numeric_value_invalid")
    return float(value)
