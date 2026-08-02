from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import DBAPIError

from app.api import create_app
from app.domain.draft import DraftSlot
from app.domain.live_context import InputReference
from app.domain.matches import MatchSummary, RayBetMatchObservation
from app.domain.odds import CollectedOddsGroup, CollectedOddsOutcome
from app.domain.postmatch import OpenDotaMatchObservation, PostmatchResult
from app.domain.rosh import RoshAnalysis, RoshScoreResult
from app.domain.strategy import StrategyRecommendation
from app.domain.streams import StreamStatus
from app.domain.teams import ProviderTeamIdentity
from app.domain.vision import VisionRecognizedState
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    DraftRepository,
    GameStateRepository,
    HealthRepository,
    HeroRepository,
    MatchRepository,
    OddsRepository,
    PostmatchRepository,
    PrematchOddsRepository,
    RoshAnalysisRepository,
    RosterRepository,
    StrategyRecommendationRepository,
    StreamRepository,
    TeamIdentityRepository,
    TeamRepository,
    VisionObservationRepository,
)
from app.infrastructure.database.schema_preflight import DLI_REVISION, run_preflight
from app.services.draft_context import DraftContextService
from app.services.drafts import DraftService
from app.services.game_states import GameStateService
from app.services.live_context import LiveMatchContextBuilder
from app.services.vision_observations import VisionObservationService
from app.settings import require_database_url
from workers.health import WorkerLease

ROOT = Path(__file__).resolve().parents[3]


def _database_statement(action: str, database_name: str) -> sql.Composed:
    return sql.SQL(f"{action} {{}}").format(sql.Identifier(database_name))


@pytest.fixture(scope="module")
def postgres_database_url() -> Iterator[str]:
    configured = os.environ.get("DATABASE_URL")
    if not configured:
        pytest.skip("DATABASE_URL is required for PostgreSQL integration tests")
    base_url = make_url(require_database_url(configured))
    database_name = f"dli_test_{uuid4().hex}"
    admin_engine = create_engine(
        base_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin_engine.connect() as connection:
        driver_connection = connection.connection.driver_connection
        with driver_connection.cursor() as cursor:
            cursor.execute(_database_statement("CREATE DATABASE", database_name))
    test_url = base_url.set(database=database_name)
    try:
        yield test_url.render_as_string(hide_password=False)
    finally:
        with admin_engine.connect() as connection:
            connection.execute(
                text(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = :database_name AND pid <> pg_backend_pid()
                    """
                ),
                {"database_name": database_name},
            )
            driver_connection = connection.connection.driver_connection
            with driver_connection.cursor() as cursor:
                cursor.execute(_database_statement("DROP DATABASE", database_name))
        admin_engine.dispose()


@pytest.fixture(scope="module")
def adopted_engine(postgres_database_url: str) -> Iterator[Engine]:
    engine = build_engine(postgres_database_url)
    _create_legacy_contract(engine)
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = postgres_database_url
    try:
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        yield engine
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        engine.dispose()


def _create_legacy_contract(engine: Engine) -> None:
    statements = (
        """
        CREATE FUNCTION live_text_timestamp_utc(value text)
        RETURNS timestamptz AS $$
            SELECT CASE
                WHEN value IS NULL OR value = '' THEN NULL
                WHEN value ~ '(Z|[+-][0-9]{2}:[0-9]{2})$' THEN value::timestamptz
                ELSE value::timestamp AT TIME ZONE 'Asia/Shanghai'
            END
        $$ LANGUAGE SQL IMMUTABLE
        """,
        "CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)",
        """
        CREATE TABLE matches (
            match_id bigint PRIMARY KEY,
            radiant_team_id bigint,
            dire_team_id bigint,
            start_time bigint,
            leagueid bigint,
            radiant_win boolean,
            duration integer,
            radiant_score integer,
            dire_score integer,
            fetched_at timestamptz DEFAULT now()
        )
        """,
        """
        CREATE TABLE match_players (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            match_id bigint,
            account_id bigint,
            player_slot integer,
            hero_id bigint,
            is_radiant boolean,
            team_id bigint
        )
        """,
        """
        CREATE TABLE teams (
            team_id bigint PRIMARY KEY,
            name text,
            tag text,
            logo_url text
        )
        """,
        """
        CREATE TABLE leagues (
            leagueid bigint PRIMARY KEY,
            name text
        )
        """,
        """
        CREATE TABLE heroes (
            hero_id bigint PRIMARY KEY,
            localized_name text,
            primary_attr text,
            attack_type text,
            roles text,
            hero_key text
        )
        """,
        """
        CREATE TABLE raybet_matches (
            raybet_match_id text PRIMARY KEY,
            tournament text,
            team_one text,
            team_two text,
            scheduled_at text,
            best_of integer,
            status text,
            live_url text,
            raw_json text NOT NULL,
            updated_at text NOT NULL
        )
        """,
        """
        CREATE TABLE odds_snapshots (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            raybet_match_id text NOT NULL,
            odds_id text NOT NULL,
            odds_group_id text,
            received_at text NOT NULL,
            price double precision NOT NULL,
            status text,
            market_type text NOT NULL,
            period text NOT NULL,
            side text,
            line double precision,
            outcome_key text NOT NULL,
            supported smallint NOT NULL,
            last_update text,
            raw_json text NOT NULL,
            CONSTRAINT uq_odds_snapshots_observation
                UNIQUE (raybet_match_id, odds_id, received_at)
        )
        """,
        """
        CREATE TABLE live_draft_mappings (
            raybet_match_id text NOT NULL,
            map_number integer NOT NULL,
            version integer NOT NULL,
            team_id bigint NOT NULL,
            side text NOT NULL,
            position integer NOT NULL,
            hero_id bigint NOT NULL,
            player_id bigint,
            source text NOT NULL,
            is_locked smallint NOT NULL,
            created_by text NOT NULL,
            created_at text NOT NULL,
            PRIMARY KEY (raybet_match_id, map_number, version, side, position)
        )
        """,
        """
        CREATE TABLE live_game_snapshots (
            snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            raybet_match_id text NOT NULL,
            map_number integer NOT NULL,
            game_time_seconds integer NOT NULL,
            radiant_networth bigint NOT NULL,
            dire_networth bigint NOT NULL,
            networth_lead bigint NOT NULL,
            radiant_kills integer,
            dire_kills integer,
            vision_confidence double precision NOT NULL,
            screenshot_path text,
            source text NOT NULL,
            captured_at text NOT NULL,
            created_by text,
            created_at text NOT NULL,
            CONSTRAINT uq_live_game_snapshot_observation
                UNIQUE (raybet_match_id, map_number, captured_at, source),
            CHECK (map_number BETWEEN 1 AND 5),
            CHECK (game_time_seconds >= 0),
            CHECK (radiant_networth >= 0),
            CHECK (dire_networth >= 0),
            CHECK (networth_lead = radiant_networth - dire_networth),
            CHECK (radiant_kills IS NULL OR radiant_kills >= 0),
            CHECK (dire_kills IS NULL OR dire_kills >= 0),
            CHECK (vision_confidence BETWEEN 0 AND 1),
            CHECK (source IN ('vision', 'manual_correction'))
        )
        """,
        """
        CREATE TABLE strict_live_map_mappings (
            mapping_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            raybet_match_id text NOT NULL,
            team_one_id bigint NOT NULL,
            team_two_id bigint NOT NULL,
            canonical_team_one_id bigint NOT NULL,
            canonical_team_two_id bigint NOT NULL
        )
        """,
        """
        CREATE TABLE strict_live_map_mapping_invalidations (
            mapping_id bigint PRIMARY KEY
        )
        """,
        """
        CREATE FUNCTION reject_live_match_input_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql
        """,
        """
        CREATE TRIGGER live_draft_mappings_append_only
        BEFORE UPDATE OR DELETE ON live_draft_mappings
        FOR EACH ROW EXECUTE FUNCTION reject_live_match_input_mutation()
        """,
        """
        CREATE TRIGGER live_game_snapshots_append_only
        BEFORE UPDATE OR DELETE ON live_game_snapshots
        FOR EACH ROW EXECUTE FUNCTION reject_live_match_input_mutation()
        """,
    )
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:version)"),
            {"version": "20260801_0020"},
        )
        connection.execute(
            text(
                """
                INSERT INTO teams (team_id, name, tag)
                VALUES (1, 'Radiant', 'RAD'), (2, 'Dire', 'DIRE')
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO heroes (
                    hero_id, localized_name, primary_attr, attack_type, roles,
                    hero_key
                ) VALUES (
                    1, 'Anti-Mage', 'agi', 'Melee', 'Carry,Escape', 'antimage'
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO raybet_matches (
                    raybet_match_id, tournament, team_one, team_two,
                    scheduled_at, best_of, status, raw_json, updated_at
                ) VALUES (
                    'match-1', 'The International', 'Radiant', 'Dire',
                    '2026-08-01T13:00:00Z', 3, '2', :raw_json,
                    '2026-08-01T12:00:00Z'
                )
                """
            ),
            {
                "raw_json": json.dumps(
                    {
                        "team": [
                            {
                                "pos": 1,
                                "team_id": 5001,
                                "team_name": "Radiant",
                            },
                            {
                                "pos": 2,
                                "team_id": 5002,
                                "team_name": "Dire",
                            },
                        ]
                    }
                )
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO strict_live_map_mappings (
                    raybet_match_id, team_one_id, team_two_id,
                    canonical_team_one_id, canonical_team_two_id
                ) VALUES ('match-1', 5001, 5002, 1, 2)
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO odds_snapshots (
                    raybet_match_id, odds_id, odds_group_id, received_at,
                    price, status, market_type, period, side, outcome_key,
                    supported, raw_json
                ) VALUES (
                    'match-1', :odds_id, 'winner-map-1',
                    '2026-08-01T12:00:00Z', :price, 'open', 'winner',
                    'map_1', :side, :side, 1, '{}'
                )
                """
            ),
            [
                {"odds_id": "radiant", "price": 1.8, "side": "radiant"},
                {"odds_id": "dire", "price": 2.1, "side": "dire"},
            ],
        )


@pytest.mark.postgres
def test_adoption_uses_independent_version_table_without_mutating_legacy(
    adopted_engine: Engine,
) -> None:
    inspector = inspect(adopted_engine)
    assert "dli_alembic_version" in inspector.get_table_names()

    with adopted_engine.connect() as connection:
        legacy_revision = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        dli_revision = connection.execute(
            text("SELECT version_num FROM dli_alembic_version")
        ).scalar_one()
        provider_ids = connection.execute(
            text(
                """
                SELECT raybet_team_one_id, raybet_team_two_id
                FROM match_state_snapshots_v2
                WHERE raybet_match_id = 'match-1'
                ORDER BY observed_at DESC, snapshot_id DESC LIMIT 1
                """
            )
        ).one()
        mapped_teams = connection.execute(
            text(
                """
                SELECT raybet_team_id, canonical_team_id
                FROM team_identity_mappings_v2
                WHERE raybet_team_id IN (5001, 5002)
                ORDER BY raybet_team_id
                """
            )
        ).all()

    assert legacy_revision == "20260801_0020"
    assert dli_revision == DLI_REVISION
    assert tuple(provider_ids) == (5001, 5002)
    assert [tuple(row) for row in mapped_teams] == [(5001, 1), (5002, 2)]
    report = run_preflight(adopted_engine)
    assert report.ready, report.to_dict()


@pytest.mark.postgres
def test_repositories_read_reused_match_team_hero_and_complete_odds(
    adopted_engine: Engine,
) -> None:
    factory = create_session_factory(adopted_engine)
    as_of = datetime(2026, 8, 1, 12, 1, tzinfo=UTC)

    matches = MatchRepository(factory).list(
        limit=20, offset=0, status="live", as_of=as_of
    )
    match_count = MatchRepository(factory).count(status="live", as_of=as_of)
    teams = TeamRepository(factory).list()
    heroes = HeroRepository(factory).list()
    odds = OddsRepository(factory).latest_complete_groups(("match-1",), as_of=as_of)

    assert matches[0].raybet_match_id == "match-1"
    assert matches[0].status == "2"
    assert match_count == 1
    assert teams[0].name == "Radiant"
    assert heroes[0].localized_name == "Anti-Mage"
    assert len(odds["match-1"].outcomes) == 2


@pytest.mark.postgres
def test_match_collector_write_is_idempotent_safe_and_causally_ordered(
    adopted_engine: Engine,
) -> None:
    repository = MatchRepository(create_session_factory(adopted_engine))
    newest = RayBetMatchObservation(
        raybet_match_id="2001",
        tournament="New Cup",
        team_one="One",
        team_two="Two",
        raybet_team_one_id=11,
        raybet_team_two_id=22,
        scheduled_at=datetime(2026, 8, 1, 13, 0, tzinfo=UTC),
        best_of=3,
        status="2",
        current_map=1,
        phase="live",
        raybet_match_type=1,
        observed_at=datetime(2026, 8, 1, 12, 0, 10, tzinfo=UTC),
    )
    stale = RayBetMatchObservation(
        raybet_match_id="2001",
        tournament="Old Cup",
        team_one="Wrong One",
        team_two="Wrong Two",
        raybet_team_one_id=33,
        raybet_team_two_id=44,
        scheduled_at=datetime(2026, 8, 1, 13, 0, tzinfo=UTC),
        best_of=3,
        status="1",
        current_map=None,
        phase="prematch",
        raybet_match_type=3,
        observed_at=datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
    )

    assert repository.upsert_observation(newest)
    assert not repository.upsert_observation(newest)
    assert not repository.upsert_observation(stale)

    with adopted_engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    """
                SELECT tournament, team_one, status, live_url, raw_json, updated_at
                FROM raybet_matches
                WHERE raybet_match_id = '2001'
                """
                )
            )
            .mappings()
            .one()
        )
        count = connection.execute(
            text("SELECT COUNT(*) FROM raybet_matches WHERE raybet_match_id = '2001'")
        ).scalar_one()
        legacy_revision = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()

    metadata = json.loads(row["raw_json"])
    assert count == 1
    assert (row["tournament"], row["team_one"], row["status"]) == (
        "New Cup",
        "One",
        "2",
    )
    assert row["live_url"] is None
    assert metadata["schema"] == "dli_raybet_match_v2"
    assert set(metadata) == {
        "schema",
        "id",
        "game_id",
        "phase",
        "raybet_match_type",
        "tournament_name",
        "start_time",
        "round",
        "status",
        "current_map",
        "team",
    }
    assert legacy_revision == "20260801_0020"


@pytest.mark.postgres
def test_match_state_snapshots_replay_map_team_and_status_as_of(
    adopted_engine: Engine,
) -> None:
    repository = MatchRepository(create_session_factory(adopted_engine))
    base = datetime(2026, 8, 1, 12, 30, tzinfo=UTC)
    observations = (
        RayBetMatchObservation(
            "history-match",
            "History Cup",
            "Alpha",
            "Beta",
            101,
            202,
            base + timedelta(hours=1),
            3,
            "1",
            None,
            "prematch",
            3,
            base,
        ),
        RayBetMatchObservation(
            "history-match",
            "History Cup",
            "Alpha",
            "Beta",
            101,
            202,
            base + timedelta(hours=1),
            3,
            "2",
            1,
            "live",
            1,
            base + timedelta(minutes=1),
        ),
        RayBetMatchObservation(
            "history-match",
            "History Cup",
            "Alpha Renamed",
            "Beta",
            101,
            202,
            base + timedelta(hours=1),
            3,
            "2",
            2,
            "live",
            1,
            base + timedelta(minutes=2),
        ),
    )
    assert all(repository.upsert_observation(item) for item in observations)

    prematch = repository.get_detail(
        "history-match", as_of=base + timedelta(seconds=30)
    )
    map_one = repository.get_detail(
        "history-match", as_of=base + timedelta(minutes=1, seconds=30)
    )
    map_two = repository.get_detail(
        "history-match", as_of=base + timedelta(minutes=2, seconds=30)
    )

    assert prematch is not None
    assert prematch.match.phase == "prematch" and prematch.current_map is None
    assert prematch.match.status == "1" and prematch.match.team_one == "Alpha"
    assert map_one is not None
    assert map_one.match.phase == "live" and map_one.current_map == 1
    assert map_one.match.team_one == "Alpha"
    assert map_two is not None
    assert map_two.current_map == 2 and map_two.match.team_one == "Alpha Renamed"
    with adopted_engine.connect() as connection:
        assert connection.execute(
            text(
                """
                SELECT COUNT(*) FROM match_state_snapshots_v2
                WHERE raybet_match_id = 'history-match'
                """
            )
        ).scalar_one() == 3
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE match_state_snapshots_v2 SET status = '5'
                        WHERE raybet_match_id = 'history-match'
                        """
                    )
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_provider_team_identity_mapping_is_explicit_and_causal(
    adopted_engine: Engine,
) -> None:
    base = datetime(2026, 8, 1, 13, tzinfo=UTC)
    with adopted_engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO teams (team_id, name)
                VALUES (8101, 'Mapped Alpha'), (8202, 'Mapped Beta')
                ON CONFLICT (team_id) DO NOTHING
                """
            )
        )
    repository = TeamIdentityRepository(create_session_factory(adopted_engine))
    repository.record(
        ProviderTeamIdentity(None, 8101, 101, 9101, 19101, "manual", base),
        created_by="operator",
    )
    repository.record(
        ProviderTeamIdentity(None, 8202, 202, 9202, 19202, "manual", base),
        created_by="operator",
    )
    repository.record(
        ProviderTeamIdentity(
            None,
            8101,
            101,
            9111,
            19101,
            "manual",
            base + timedelta(minutes=1),
        ),
        created_by="operator",
    )

    before = repository.latest_pair_for_raybet(
        101, 202, as_of=base + timedelta(seconds=30)
    )
    after = repository.latest_pair_for_raybet(
        101, 202, as_of=base + timedelta(minutes=2)
    )

    assert before is not None and after is not None
    assert before.team_one.canonical_team_id == 8101
    assert before.team_one.raybet_team_id == 101
    assert before.team_one.opendota_team_id == 9101
    assert before.team_one.stratz_team_id == 19101
    assert after.team_one.opendota_team_id == 9111
    assert after.team_two.raybet_team_id == 202


@pytest.mark.postgres
def test_draft_context_reuses_positioned_roster_without_future_data(
    adopted_engine: Engine,
) -> None:
    factory = create_session_factory(adopted_engine)
    base = datetime(2026, 8, 1, 15, tzinfo=UTC)
    with adopted_engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO teams (team_id, name, tag)
                VALUES (8301, 'Roster Alpha', 'RA'),
                       (8302, 'Roster Beta', 'RB')
                """
            )
        )
        connection.execute(
            text(
                """
                CREATE TABLE player_role_assignments (
                    assignment_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    match_id bigint NOT NULL,
                    account_id bigint,
                    purpose text NOT NULL,
                    position integer,
                    assignment_source text NOT NULL,
                    confidence double precision NOT NULL,
                    input_cutoff text NOT NULL,
                    created_at text NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                """
                CREATE TABLE player_map_facts (
                    fact_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    account_id bigint,
                    facts_json text NOT NULL,
                    created_at text NOT NULL
                )
                """
            )
        )
        historical_at = base - timedelta(days=1)
        connection.execute(
            text(
                """
                INSERT INTO matches (
                    match_id, radiant_team_id, dire_team_id, start_time,
                    fetched_at
                ) VALUES
                    (73001, 8301, 9001, :start_time, :fetched_at),
                    (73002, 9002, 8302, :start_time, :fetched_at),
                    (73003, 8301, 9003, :future_start, :future_fetched_at)
                """
            ),
            {
                "start_time": int(historical_at.timestamp()),
                "fetched_at": historical_at + timedelta(hours=1),
                "future_start": int((base - timedelta(hours=1)).timestamp()),
                "future_fetched_at": base + timedelta(hours=1),
            },
        )
        roster_rows = [
            {
                "match_id": 73001,
                "account_id": 83100 + position,
                "player_slot": position - 1,
                "team_id": 8301,
            }
            for position in range(1, 6)
        ] + [
            {
                "match_id": 73002,
                "account_id": 83200 + position,
                "player_slot": 127 + position,
                "team_id": 8302,
            }
            for position in range(1, 6)
        ] + [
            {
                "match_id": 73003,
                "account_id": 83900 + position,
                "player_slot": position - 1,
                "team_id": 8301,
            }
            for position in range(1, 6)
        ]
        connection.execute(
            text(
                """
                INSERT INTO match_players (
                    match_id, account_id, player_slot, team_id, is_radiant
                ) VALUES (
                    :match_id, :account_id, :player_slot, :team_id,
                    :is_radiant
                )
                """
            ),
            [
                {
                    **row,
                    "is_radiant": int(row["player_slot"]) < 128,
                }
                for row in roster_rows
            ],
        )
        visible_players = [
            row for row in roster_rows if int(row["match_id"]) != 73003
        ]
        connection.execute(
            text(
                """
                INSERT INTO player_role_assignments (
                    match_id, account_id, purpose, position,
                    assignment_source, confidence, input_cutoff, created_at
                ) VALUES (
                    :match_id, :account_id, 'expected_position', :position,
                    'historical_pattern', 0.9, :input_cutoff, :created_at
                )
                """
            ),
            [
                {
                    "match_id": row["match_id"],
                    "account_id": row["account_id"],
                    "position": index % 5 + 1,
                    "input_cutoff": historical_at.isoformat(),
                    "created_at": (historical_at + timedelta(hours=2)).isoformat(),
                }
                for index, row in enumerate(visible_players)
            ],
        )
        connection.execute(
            text(
                """
                INSERT INTO player_map_facts (
                    account_id, facts_json, created_at
                ) VALUES (:account_id, :facts_json, :created_at)
                """
            ),
            [
                {
                    "account_id": row["account_id"],
                    "facts_json": json.dumps(
                        {"name": f"Player {row['account_id']}"}
                    ),
                    "created_at": historical_at.isoformat(),
                }
                for row in visible_players
            ],
        )
    MatchRepository(factory).upsert_observation(
        RayBetMatchObservation(
            "draft-context-match",
            "Roster Cup",
            "Roster Alpha",
            "Roster Beta",
            831,
            832,
            base,
            3,
            "2",
            1,
            "live",
            2,
            base,
        )
    )
    identities = TeamIdentityRepository(factory)
    identities.record(
        ProviderTeamIdentity(None, 8301, 831, None, None, "manual", base),
        created_by="operator",
    )
    identities.record(
        ProviderTeamIdentity(None, 8302, 832, None, None, "manual", base),
        created_by="operator",
    )

    context = DraftContextService(
        MatchRepository(factory),
        identities,
        RosterRepository(factory),
        HeroRepository(factory),
    ).prepare("draft-context-match", as_of=base + timedelta(minutes=1))

    assert context.status == "ready"
    assert [team.canonical_team_id for team in context.teams] == [8301, 8302]
    assert context.teams[0].roster_match_id == 73001
    assert [player.position for player in context.teams[0].players] == [1, 2, 3, 4, 5]
    assert context.teams[0].players[0].player_name == "Player 83101"
    assert all(player.player_id < 83900 for player in context.teams[0].players)


@pytest.mark.postgres
def test_prematch_odds_remain_isolated_when_same_match_turns_live(
    adopted_engine: Engine,
) -> None:
    factory = create_session_factory(adopted_engine)
    matches = MatchRepository(factory)
    prematch_odds = PrematchOddsRepository(factory)
    live_odds = OddsRepository(factory)
    base = datetime(2026, 8, 1, 14, tzinfo=UTC)
    matches.upsert_observation(
        RayBetMatchObservation(
            "phase-match",
            "Phase Cup",
            "One",
            "Two",
            301,
            302,
            base + timedelta(hours=1),
            3,
            "1",
            None,
            "prematch",
            3,
            base,
        )
    )
    prematch_group = CollectedOddsGroup(
        "phase-match",
        "prematch-map-one",
        "winner",
        "map_1",
        base + timedelta(seconds=1),
        (
            CollectedOddsOutcome(
                "pre-one", "team_one", None, "team_one", 1.7, "1", base
            ),
            CollectedOddsOutcome(
                "pre-two", "team_two", None, "team_two", 2.2, "1", base
            ),
        ),
    )
    assert prematch_odds.insert_complete_group(prematch_group) == 2
    matches.upsert_observation(
        RayBetMatchObservation(
            "phase-match",
            "Phase Cup",
            "One",
            "Two",
            301,
            302,
            base + timedelta(hours=1),
            3,
            "2",
            1,
            "live",
            1,
            base + timedelta(minutes=1),
        )
    )
    live_group = CollectedOddsGroup(
        "phase-match",
        "live-map-one",
        "winner",
        "map_1",
        base + timedelta(minutes=1, seconds=1),
        (
            CollectedOddsOutcome(
                "live-one", "team_one", None, "team_one", 1.9, "1", base
            ),
            CollectedOddsOutcome(
                "live-two", "team_two", None, "team_two", 2.0, "1", base
            ),
        ),
    )
    assert live_odds.insert_complete_group(live_group) == 2

    as_of = base + timedelta(minutes=2)
    stored_prematch = prematch_odds.latest_complete_group_for_period(
        "phase-match", period="map_1", as_of=as_of
    )
    stored_live = live_odds.latest_complete_group_for_period(
        "phase-match", period="map_1", as_of=as_of
    )
    assert stored_prematch is not None and stored_prematch.odds_group_id == (
        "prematch-map-one"
    )
    assert stored_live is not None and stored_live.odds_group_id == "live-map-one"
    assert "phase-match" in matches.list_phase_ids(
        phase="prematch", as_of=base + timedelta(seconds=30), limit=100
    )
    assert "phase-match" in {
        match.raybet_match_id
        for match in matches.list(
            limit=100,
            offset=0,
            status="prematch",
            as_of=base + timedelta(seconds=30),
        )
    }
    assert "phase-match" in matches.list_phase_ids(
        phase="live", as_of=as_of, limit=100
    )


@pytest.mark.postgres
def test_odds_collector_writes_complete_group_idempotently_with_safe_evidence(
    adopted_engine: Engine,
) -> None:
    repository = OddsRepository(create_session_factory(adopted_engine))
    observed_at = datetime(2026, 8, 1, 12, 2, tzinfo=UTC)
    group = CollectedOddsGroup(
        raybet_match_id="match-1",
        odds_group_id="winner-map-2",
        market_type="winner",
        period="map_2",
        observed_at=observed_at,
        outcomes=(
            CollectedOddsOutcome(
                odds_id="map-2-one",
                side="team_one",
                line=None,
                outcome_key="team_one",
                price=1.75,
                status="1",
                source_observed_at=datetime(2026, 8, 1, 12, 1, 59, tzinfo=UTC),
            ),
            CollectedOddsOutcome(
                odds_id="map-2-two",
                side="team_two",
                line=None,
                outcome_key="team_two",
                price=2.2,
                status="1",
                source_observed_at=datetime(2026, 8, 1, 12, 1, 59, tzinfo=UTC),
            ),
        ),
    )

    assert repository.insert_complete_group(group) == 2
    assert repository.insert_complete_group(group) == 0

    with adopted_engine.connect() as connection:
        rows = tuple(
            connection.execute(
                text(
                    """
                    SELECT received_at, last_update, raw_json
                    FROM odds_snapshots
                    WHERE odds_group_id = 'winner-map-2'
                    ORDER BY odds_id
                    """
                )
            ).mappings()
        )
        legacy_revision = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()

    assert len(rows) == 2
    assert {row["received_at"] for row in rows} == {observed_at.isoformat()}
    assert {row["last_update"] for row in rows} == {"2026-08-01T12:01:59+00:00"}
    assert all(
        set(json.loads(row["raw_json"]))
        == {"schema", "odds_id", "odds_group_id", "source_observed_at"}
        for row in rows
    )
    assert legacy_revision == "20260801_0020"


@pytest.mark.postgres
def test_stream_status_is_append_only_and_contains_no_capability(
    adopted_engine: Engine,
) -> None:
    repository = StreamRepository(create_session_factory(adopted_engine))
    observed_at = datetime(2026, 8, 1, 12, 3, tzinfo=UTC)
    status = StreamStatus(
        raybet_match_id="match-1",
        available=True,
        source="raybet",
        observed_at=observed_at,
    )

    assert repository.record(status)
    assert not repository.record(status)
    assert repository.latest("match-1", as_of=observed_at) == status

    inspector = inspect(adopted_engine)
    columns = {
        str(column["name"])
        for column in inspector.get_columns("stream_observations_v2")
    }
    assert not columns.intersection({"url", "live_url", "stream_url"})

    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE stream_observations_v2
                        SET available = 0
                        WHERE raybet_match_id = 'match-1'
                        """
                    )
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_vision_observation_acceptance_is_safe_idempotent_and_append_only(
    adopted_engine: Engine,
) -> None:
    repository = VisionObservationRepository(create_session_factory(adopted_engine))
    service = VisionObservationService(repository)
    captured_at = datetime(2026, 8, 1, 12, 4, 30, tzinfo=UTC)
    state = VisionRecognizedState(600, 20_000, 18_500, 10, 7, False, 0.95)

    accepted = service.observe(
        "vision-match",
        1,
        recognized=state,
        frame_sha256="a" * 64,
        captured_at=captured_at,
    )
    retry = service.observe(
        "vision-match",
        1,
        recognized=state,
        frame_sha256="a" * 64,
        captured_at=captured_at,
    )
    display_only = service.observe(
        "vision-match",
        1,
        recognized=VisionRecognizedState(
            605,
            None,
            None,
            10,
            7,
            None,
            0.95,
            "radiant",
            11_000,
            11_999,
        ),
        frame_sha256="b" * 64,
        captured_at=captured_at.replace(second=31),
    )

    assert accepted is not None and retry == accepted
    assert accepted.acceptance == "accepted"
    assert display_only is not None and display_only.acceptance == "display_only"
    inspector = inspect(adopted_engine)
    columns = {
        column["name"] for column in inspector.get_columns("vision_observations_v2")
    }
    assert not columns.intersection({"url", "stream_url", "payload", "frame_path"})
    with adopted_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM vision_observations_v2")
            ).scalar_one()
            == 2
        )
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE vision_observations_v2 SET confidence = 1.0
                        WHERE observation_id = :observation_id
                        """
                    ),
                    {"observation_id": accepted.observation_id},
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_live_context_replays_locked_accepted_inputs_with_manual_authority(
    adopted_engine: Engine,
) -> None:
    factory = create_session_factory(adopted_engine)
    matches = MatchRepository(factory)
    odds = OddsRepository(factory)
    streams = StreamRepository(factory)
    drafts = DraftRepository(factory)
    game_states = GameStateRepository(factory)
    vision = VisionObservationRepository(factory)
    vision_service = VisionObservationService(vision)
    game_state_service = GameStateService(game_states)
    base = datetime(2026, 8, 1, 16, tzinfo=UTC)
    matches.upsert_observation(
        RayBetMatchObservation(
            "context-match",
            "League",
            "Radiant",
            "Dire",
            1,
            2,
            base - timedelta(hours=1),
            3,
            "2",
            1,
            "live",
            1,
            base,
        )
    )
    odds.insert_complete_group(
        CollectedOddsGroup(
            "context-match",
            "context-group",
            "map_winner",
            "map_1",
            base + timedelta(seconds=10),
            (
                CollectedOddsOutcome(
                    "context-one", "team_one", None, "one", 1.8, "open", base
                ),
                CollectedOddsOutcome(
                    "context-two", "team_two", None, "two", 2.1, "open", base
                ),
            ),
        )
    )
    streams.record(
        StreamStatus("context-match", True, "raybet", base + timedelta(seconds=11))
    )
    slots = tuple(
        DraftSlot(
            1 if side == "radiant" else 2,
            side,
            position,
            hero_id,
        )
        for hero_id, (side, position) in enumerate(
            (
                *(("radiant", value) for value in range(1, 6)),
                *(("dire", value) for value in range(1, 6)),
            ),
            start=1,
        )
    )
    draft_service = DraftService(drafts)
    draft_service.save_draft(
        "context-match",
        1,
        slots=slots,
        actor="operator",
        created_at=base + timedelta(seconds=12),
    )
    draft_service.lock(
        "context-match",
        1,
        actor="operator",
        created_at=base + timedelta(seconds=13),
    )
    vision_service.observe(
        "context-match",
        1,
        recognized=VisionRecognizedState(600, 20_000, 18_500, 10, 7, False, 0.95),
        frame_sha256="c" * 64,
        captured_at=base + timedelta(seconds=14),
    )
    vision_service.observe(
        "context-match",
        1,
        recognized=VisionRecognizedState(605, 20_100, 18_600, 10, 7, False, 0.7),
        frame_sha256="d" * 64,
        captured_at=base + timedelta(seconds=16),
    )
    game_state_service.correct(
        "context-match",
        1,
        game_time_seconds=610,
        radiant_networth=20_200,
        dire_networth=18_700,
        radiant_kills=11,
        dire_kills=7,
        actor="operator",
        captured_at=base + timedelta(seconds=20),
    )
    with adopted_engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO teams (team_id, name) VALUES (2, 'Dire')
                ON CONFLICT (team_id) DO NOTHING
                """
            )
        )
    identities = TeamIdentityRepository(factory)
    identities.record(
        ProviderTeamIdentity(None, 1, 1, 101, 1001, "manual", base),
        created_by="operator",
    )
    identities.record(
        ProviderTeamIdentity(None, 2, 2, 202, 1002, "manual", base),
        created_by="operator",
    )
    builder = LiveMatchContextBuilder(
        matches, odds, drafts, game_states, vision, streams, identities
    )

    before_manual = builder.build(
        "context-match", 1, as_of=base + timedelta(seconds=17)
    )
    after_manual = builder.build("context-match", 1, as_of=base + timedelta(seconds=21))

    assert before_manual.game_state is not None
    assert before_manual.game_state.source == "vision"
    assert before_manual.game_state.captured_at == base + timedelta(seconds=14)
    assert before_manual.draft is not None and before_manual.draft.is_locked
    assert before_manual.readiness.blockers == ("rosh.analysis_missing",)
    assert after_manual.game_state is not None
    assert after_manual.game_state.source == "manual_correction"
    assert all(
        reference.observed_at <= after_manual.as_of
        for reference in after_manual.input_references
    )


@pytest.mark.postgres
def test_rosh_analysis_is_idempotent_safe_and_append_only(
    adopted_engine: Engine,
) -> None:
    repository = RoshAnalysisRepository(create_session_factory(adopted_engine))
    analysis = RoshAnalysis(
        None,
        "rosh-match",
        1,
        2,
        RoshScoreResult(
            8.7,
            None,
            None,
            "radiant",
            0.8,
            "pure",
            0,
            1_785_542_400,
            1_785_196_800,
            datetime(2026, 8, 1, 16, 59, tzinfo=UTC),
            ("radiant scaling window",),
            (("stratz_response_sha256", "b" * 64),),
            "dematus-rosh/test",
            "b" * 64,
            "a" * 64,
        ),
        datetime(2026, 8, 1, 17, tzinfo=UTC),
    )

    saved = repository.record(analysis)
    retry = repository.record(analysis)

    assert saved == retry
    assert (
        repository.latest_for_draft(
            "rosh-match",
            1,
            2,
            as_of=datetime(2026, 8, 1, 16, 59, 30, tzinfo=UTC),
        )
        is None
    )
    assert (
        repository.latest_for_draft(
            "rosh-match",
            1,
            2,
            as_of=datetime(2026, 8, 1, 17, tzinfo=UTC),
        )
        == saved
    )
    with adopted_engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    """
                SELECT factors_json, source_ref_json
                FROM rosh_analyses_v2 WHERE analysis_id = :analysis_id
                """
                ),
                {"analysis_id": saved.analysis_id},
            )
            .mappings()
            .one()
        )
        assert row["factors_json"] == ["radiant scaling window"]
        assert row["source_ref_json"] == {"stratz_response_sha256": "b" * 64}
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE rosh_analyses_v2 SET confidence = 1.0
                        WHERE analysis_id = :analysis_id
                        """
                    ),
                    {"analysis_id": saved.analysis_id},
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_strategy_recommendation_is_idempotent_causal_and_append_only(
    adopted_engine: Engine,
) -> None:
    repository = StrategyRecommendationRepository(
        create_session_factory(adopted_engine)
    )
    decided_at = datetime(2026, 8, 1, 17, 1, tzinfo=UTC)
    recommendation = StrategyRecommendation(
        None,
        "strategy-match",
        1,
        "live-strategy/1.0.0",
        "observe",
        "radiant",
        "winner",
        None,
        1.8,
        None,
        0.52,
        None,
        0.7,
        "medium",
        ("Signals support radiant without a calibrated value edge.",),
        ("strategy.model_probability_unavailable",),
        (InputReference("odds", "strategy-match:winner-map-1", decided_at),),
        "c" * 64,
        decided_at,
    )

    saved = repository.record(recommendation)
    retry = repository.record(recommendation)

    assert saved == retry
    assert (
        repository.latest(
            "strategy-match",
            1,
            as_of=decided_at - timedelta(seconds=1),
        )
        is None
    )
    assert repository.latest("strategy-match", 1, as_of=decided_at) == saved
    assert repository.history("strategy-match", 1, as_of=decided_at, limit=10) == (
        saved,
    )
    assert repository.list_history(
        as_of=decided_at - timedelta(seconds=1), limit=10, offset=0
    ) == ()
    assert repository.list_history(
        as_of=decided_at, limit=10, offset=0
    ) == (saved,)
    with adopted_engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    """
                SELECT reasons_json, warnings_json, context_ref_json
                FROM strategy_recommendations_v2
                WHERE recommendation_id = :recommendation_id
                """
                ),
                {"recommendation_id": saved.recommendation_id},
            )
            .mappings()
            .one()
        )
        assert row["reasons_json"] == [
            "Signals support radiant without a calibrated value edge."
        ]
        assert row["warnings_json"] == ["strategy.model_probability_unavailable"]
        assert row["context_ref_json"][0]["input_type"] == "odds"
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        DELETE FROM strategy_recommendations_v2
                        WHERE recommendation_id = :recommendation_id
                        """
                    ),
                    {"recommendation_id": saved.recommendation_id},
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_postmatch_result_evaluates_recommendation_idempotently_and_append_only(
    adopted_engine: Engine,
) -> None:
    recommendations = StrategyRecommendationRepository(
        create_session_factory(adopted_engine)
    )
    repository = PostmatchRepository(create_session_factory(adopted_engine))
    observed_at = datetime(2026, 8, 1, 18, tzinfo=UTC)
    with adopted_engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO teams (team_id, name)
                VALUES (7101, 'Post A'), (7202, 'Post B')
                ON CONFLICT (team_id) DO NOTHING
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO leagues (leagueid, name) VALUES (7303, 'Post League')
                ON CONFLICT (leagueid) DO NOTHING
                """
            )
        )
    mapping_repository = TeamIdentityRepository(
        create_session_factory(adopted_engine)
    )
    mapping_repository.record(
        ProviderTeamIdentity(
            None, 7101, 11, 7101, 17101, "manual", observed_at
        ),
        created_by="operator",
    )
    mapping_repository.record(
        ProviderTeamIdentity(
            None, 7202, 22, 7202, 17202, "manual", observed_at
        ),
        created_by="operator",
    )
    team_pair = mapping_repository.latest_pair_for_raybet(
        11, 22, as_of=observed_at
    )
    assert team_pair is not None
    identity = repository.resolve_opendota_identity(
        MatchSummary(
            "postmatch-strategy",
            "Post League",
            "Post A",
            "Post B",
            observed_at,
            3,
            "5",
            observed_at,
            11,
            22,
        ),
        team_pair,
    )
    assert identity is not None
    core = repository.insert_core_match(
        OpenDotaMatchObservation(
            9001,
            identity.opendota_team_one_id,
            identity.opendota_team_two_id,
            identity.league_id,
            int(observed_at.timestamp()),
            True,
            2400,
            30,
            20,
            (1, 2, 3, 4, 5),
            (6, 7, 8, 9, 10),
            observed_at,
            "f" * 64,
        )
    )
    assert core.dota_match_id == 9001
    assert core.evidence_hash == "f" * 64
    assert (
        repository.insert_core_match(
            OpenDotaMatchObservation(
                9001,
                identity.opendota_team_one_id,
                identity.opendota_team_two_id,
                identity.league_id,
                int(observed_at.timestamp()),
                True,
                2400,
                30,
                20,
                (1, 2, 3, 4, 5),
                (6, 7, 8, 9, 10),
                observed_at,
                "f" * 64,
            )
        )
        == core
    )
    decided_at = observed_at - timedelta(minutes=1)
    recommendations.record(
        StrategyRecommendation(
            None,
            "postmatch-strategy",
            1,
            "live-strategy/1.0.0",
            "observe",
            "radiant",
            "winner",
            None,
            1.8,
            None,
            None,
            None,
            0.7,
            "medium",
            ("aligned",),
            (),
            (InputReference("odds", "g1", decided_at),),
            "e" * 64,
            decided_at,
        )
    )
    result = PostmatchResult(
        None,
        "postmatch-strategy",
        1,
        2,
        "confirmed",
        "radiant",
        "radiant",
        "radiant",
        9001,
        2400,
        30,
        20,
        (),
        "a" * 64,
        "b" * 64,
        "d" * 64,
        observed_at,
    )

    saved = repository.record(result)
    assert repository.record(result) == saved
    assert repository.evaluate(saved, evaluated_at=observed_at) == 1
    assert repository.evaluate(saved, evaluated_at=observed_at) == 0
    replay = repository.replay("postmatch-strategy", 1)
    assert replay is not None
    assert replay.result == saved
    assert replay.recommendations[0].evaluation is not None
    assert replay.recommendations[0].evaluation.recommendation_correct is True

    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE postmatch_results_v2 SET status = 'pending'
                        WHERE result_id = :result_id
                        """
                    ),
                    {"result_id": saved.result_id},
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_worker_health_is_a_safe_mutable_projection(adopted_engine: Engine) -> None:
    repository = HealthRepository(create_session_factory(adopted_engine))
    first = datetime(2026, 8, 1, 18, tzinfo=UTC)
    second = first + timedelta(seconds=5)

    repository.record(
        "strategy",
        status="degraded",
        heartbeat_at=first,
        error_code="strategy.cycle_degraded",
        details={"errors": 1},
    )
    repository.record(
        "strategy",
        status="ok",
        heartbeat_at=second,
        details={"evaluated": 3},
    )

    component = repository.list()[0]
    assert component.status == "ok"
    assert component.heartbeat_at == second
    assert component.last_success_at == second
    assert component.last_error_at == first
    assert dict(component.details) == {"evaluated": 3}


@pytest.mark.postgres
def test_worker_lease_allows_only_one_same_component(adopted_engine: Engine) -> None:
    first = WorkerLease.try_acquire(adopted_engine, "test-odds-worker")
    assert first is not None
    try:
        assert WorkerLease.try_acquire(adopted_engine, "test-odds-worker") is None
        other = WorkerLease.try_acquire(adopted_engine, "test-match-worker")
        assert other is not None
        other.close()
    finally:
        first.close()

    retry = WorkerLease.try_acquire(adopted_engine, "test-odds-worker")
    assert retry is not None
    retry.close()


@pytest.mark.postgres
def test_runtime_app_starts_after_preflight_and_reads_legacy_live_status(
    adopted_engine: Engine,
) -> None:
    with TestClient(create_app()) as client:
        response = client.get(
            "/api/matches",
            params={"status": "live", "as_of": "2026-08-01T12:01:00Z"},
        )

    assert response.status_code == 200
    assert response.json()["items"][0]["status"] == "2"


@pytest.mark.postgres
def test_match_map_detail_reads_causal_odds_and_safe_stream_status(
    adopted_engine: Engine,
) -> None:
    observed_at = datetime(2026, 8, 1, 12, 4, tzinfo=UTC)
    StreamRepository(create_session_factory(adopted_engine)).record(
        StreamStatus("match-1", True, "raybet", observed_at)
    )
    MatchRepository(create_session_factory(adopted_engine)).upsert_observation(
        RayBetMatchObservation(
            "match-1",
            "The International",
            "Radiant",
            "Dire",
            1,
            2,
            datetime(2026, 8, 1, 13, tzinfo=UTC),
            3,
            "2",
            1,
            "live",
            1,
            observed_at,
        )
    )

    with TestClient(create_app()) as client:
        response = client.get(
            "/api/matches/match-1/maps/1",
            params={"as_of": "2026-08-01T12:04:00Z"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["current_map"] == 1
    assert payload["selected_map"] == 1
    assert payload["match"]["latest_odds"]["period"] == "map_1"
    assert payload["stream_status"]["available"] is True
    assert payload["readiness"]["stream"] == "ready"
    assert "live_url" not in response.text
    assert "m3u8" not in response.text


@pytest.mark.postgres
def test_manual_draft_save_and_lock_are_append_only(
    adopted_engine: Engine,
) -> None:
    repository = DraftRepository(create_session_factory(adopted_engine))
    service = DraftService(repository)
    slots = tuple(
        DraftSlot(
            1 if side == "radiant" else 2,
            side,
            position,
            hero_id,
        )
        for hero_id, (side, position) in enumerate(
            (
                *(("radiant", position) for position in range(1, 6)),
                *(("dire", position) for position in range(1, 6)),
            ),
            start=1,
        )
    )
    draft_at = datetime(2026, 8, 1, 12, 5, tzinfo=UTC)
    lock_at = datetime(2026, 8, 1, 12, 5, 1, tzinfo=UTC)

    draft = service.save_draft(
        "match-1", 1, slots=slots, actor="operator", created_at=draft_at
    )
    locked = service.lock("match-1", 1, actor="operator", created_at=lock_at)

    assert draft.version == 1 and not draft.is_locked
    assert locked.version == 2 and locked.is_locked
    assert repository.latest("match-1", 1, as_of=draft_at) == draft
    assert repository.latest("match-1", 1, as_of=lock_at) == locked
    with adopted_engine.connect() as connection:
        assert (
            connection.execute(
                text(
                    """
                SELECT COUNT(*) FROM live_draft_mappings
                WHERE raybet_match_id = 'match-1' AND map_number = 1
                """
                )
            ).scalar_one()
            == 20
        )
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE live_draft_mappings SET is_locked = 1
                        WHERE raybet_match_id = 'match-1' AND version = 1
                        """
                    )
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_game_state_causal_authority_and_append_only_contract(
    adopted_engine: Engine,
) -> None:
    repository = GameStateRepository(create_session_factory(adopted_engine))
    service = GameStateService(repository)
    first_vision_at = datetime(2026, 8, 1, 13, 0, tzinfo=UTC)
    manual_at = datetime(2026, 8, 1, 13, 5, tzinfo=UTC)
    latest_vision_at = datetime(2026, 8, 1, 13, 10, tzinfo=UTC)
    with adopted_engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO live_game_snapshots (
                    raybet_match_id, map_number, game_time_seconds,
                    radiant_networth, dire_networth, networth_lead,
                    radiant_kills, dire_kills, vision_confidence,
                    screenshot_path, source, captured_at, created_by, created_at
                ) VALUES
                    ('state-match', 1, 540, 18000, 17500, 500, 8, 6, 0.95,
                     'safe-frame-ref', 'vision', :first_at, NULL, :first_at),
                    ('state-match', 1, 660, 22000, 21000, 1000, 12, 9, 0.98,
                     'safe-frame-ref-2', 'vision', :latest_at, NULL, :latest_at)
                """
            ),
            {
                "first_at": first_vision_at.isoformat(),
                "latest_at": latest_vision_at.isoformat(),
            },
        )

    corrected = service.correct(
        "state-match",
        1,
        game_time_seconds=600,
        radiant_networth=20_000,
        dire_networth=18_500,
        radiant_kills=10,
        dire_kills=7,
        actor="operator",
        captured_at=manual_at,
    )

    before_manual = repository.latest(
        "state-match",
        1,
        as_of=datetime(2026, 8, 1, 13, 4, tzinfo=UTC),
    )
    after_newer_vision = repository.latest(
        "state-match",
        1,
        as_of=datetime(2026, 8, 1, 13, 11, tzinfo=UTC),
    )

    assert before_manual is not None and before_manual.source == "vision"
    assert before_manual.captured_at == first_vision_at
    assert after_newer_vision == corrected
    assert corrected.source == "manual_correction"
    assert corrected.networth_lead == 1_500
    with adopted_engine.connect() as connection:
        manual_row = (
            connection.execute(
                text(
                    """
                SELECT networth_lead, vision_confidence, screenshot_path, source
                FROM live_game_snapshots
                WHERE snapshot_id = :snapshot_id
                """
                ),
                {"snapshot_id": corrected.snapshot_id},
            )
            .mappings()
            .one()
        )
        assert dict(manual_row) == {
            "networth_lead": 1_500,
            "vision_confidence": 1.0,
            "screenshot_path": None,
            "source": "manual_correction",
        }
        assert (
            connection.execute(
                text(
                    """
                SELECT COUNT(*) FROM live_game_snapshots
                WHERE raybet_match_id = 'state-match' AND map_number = 1
                """
                )
            ).scalar_one()
            == 3
        )
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text(
                        """
                        UPDATE live_game_snapshots SET game_time_seconds = 601
                        WHERE snapshot_id = :snapshot_id
                        """
                    ),
                    {"snapshot_id": corrected.snapshot_id},
                )
        finally:
            transaction.rollback()


@pytest.mark.postgres
def test_preflight_reports_a_missing_repository_column(
    adopted_engine: Engine,
) -> None:
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("ALTER TABLE heroes RENAME roles TO legacy_roles"))
            report = run_preflight(connection)
        finally:
            transaction.rollback()

    failed = {check.code: check for check in report.checks if check.status == "fail"}
    assert failed["schema.columns.heroes"].details == {
        "missing": ["roles"],
        "incompatible": [],
    }


@pytest.mark.postgres
def test_preflight_reports_missing_odds_idempotency_constraint(
    adopted_engine: Engine,
) -> None:
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(
                text(
                    """
                    ALTER TABLE odds_snapshots
                    DROP CONSTRAINT uq_odds_snapshots_observation
                    """
                )
            )
            report = run_preflight(connection)
        finally:
            transaction.rollback()

    failed_codes = {check.code for check in report.checks if check.status == "fail"}
    assert "schema.unique.odds_snapshots" in failed_codes


@pytest.mark.postgres
def test_preflight_reports_a_missing_timestamp_parser(
    adopted_engine: Engine,
) -> None:
    with adopted_engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("DROP FUNCTION live_text_timestamp_utc(text)"))
            report = run_preflight(connection)
        finally:
            transaction.rollback()

    failed_codes = {check.code for check in report.checks if check.status == "fail"}
    assert "schema.function.live_text_timestamp_utc" in failed_codes
