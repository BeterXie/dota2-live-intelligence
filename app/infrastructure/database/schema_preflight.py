"""Inventory and fail-closed checks for adopting the reused PostgreSQL schema."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Integer,
    SmallInteger,
    String,
    Text,
    inspect,
    text,
)
from sqlalchemy.engine import Connection, Engine

DLI_REVISION = "0011_draft_context_backfill"
DLI_VERSION_TABLE = "dli_alembic_version"
LEGACY_VERSION_TABLE = "alembic_version"

ExpectedType = type[Any]

REQUIRED_COLUMNS: dict[str, dict[str, ExpectedType]] = {
    "matches": {
        "match_id": BigInteger,
        "radiant_team_id": BigInteger,
        "dire_team_id": BigInteger,
        "start_time": BigInteger,
        "leagueid": BigInteger,
        "radiant_win": Boolean,
        "duration": Integer,
        "radiant_score": Integer,
        "dire_score": Integer,
        "fetched_at": DateTime,
    },
    "match_players": {
        "match_id": BigInteger,
        "account_id": BigInteger,
        "player_slot": Integer,
        "hero_id": BigInteger,
        "is_radiant": Boolean,
        "team_id": BigInteger,
    },
    "teams": {
        "team_id": BigInteger,
        "name": Text,
        "tag": Text,
        "logo_url": Text,
    },
    "leagues": {
        "leagueid": BigInteger,
        "name": Text,
    },
    "heroes": {
        "hero_id": BigInteger,
        "localized_name": Text,
        "primary_attr": Text,
        "attack_type": Text,
        "roles": Text,
        "hero_key": Text,
    },
    "raybet_matches": {
        "raybet_match_id": Text,
        "tournament": Text,
        "team_one": Text,
        "team_two": Text,
        "scheduled_at": Text,
        "best_of": Integer,
        "status": Text,
        "live_url": Text,
        "raw_json": Text,
        "updated_at": Text,
    },
    "odds_snapshots": {
        "id": BigInteger,
        "raybet_match_id": Text,
        "odds_id": Text,
        "odds_group_id": Text,
        "received_at": Text,
        "price": Float,
        "status": Text,
        "market_type": Text,
        "period": Text,
        "side": Text,
        "line": Float,
        "outcome_key": Text,
        "supported": SmallInteger,
        "last_update": Text,
        "raw_json": Text,
    },
    "live_draft_mappings": {
        "raybet_match_id": Text,
        "map_number": Integer,
        "version": Integer,
        "team_id": BigInteger,
        "side": Text,
        "position": Integer,
        "hero_id": BigInteger,
        "player_id": BigInteger,
        "source": Text,
        "is_locked": SmallInteger,
        "created_by": Text,
        "created_at": Text,
    },
    "live_game_snapshots": {
        "snapshot_id": BigInteger,
        "raybet_match_id": Text,
        "map_number": Integer,
        "game_time_seconds": Integer,
        "radiant_networth": BigInteger,
        "dire_networth": BigInteger,
        "networth_lead": BigInteger,
        "radiant_kills": Integer,
        "dire_kills": Integer,
        "vision_confidence": Float,
        "screenshot_path": Text,
        "source": Text,
        "captured_at": Text,
        "created_by": Text,
        "created_at": Text,
    },
}

RUNTIME_REQUIRED_COLUMNS: dict[str, dict[str, ExpectedType]] = {
    "team_identity_mappings_v2": {
        "mapping_id": BigInteger,
        "canonical_team_id": BigInteger,
        "raybet_team_id": BigInteger,
        "opendota_team_id": BigInteger,
        "stratz_team_id": BigInteger,
        "source": Text,
        "created_by": Text,
        "input_hash": String,
        "observed_at": DateTime,
        "created_at": DateTime,
    },
    "match_state_snapshots_v2": {
        "snapshot_id": BigInteger,
        "raybet_match_id": Text,
        "phase": Text,
        "raybet_match_type": Integer,
        "tournament": Text,
        "team_one_name": Text,
        "team_two_name": Text,
        "raybet_team_one_id": BigInteger,
        "raybet_team_two_id": BigInteger,
        "scheduled_at": DateTime,
        "best_of": Integer,
        "status": Text,
        "current_map": Integer,
        "state_hash": Text,
        "observed_at": DateTime,
        "created_at": DateTime,
    },
    "prematch_odds_snapshots_v2": {
        "snapshot_id": BigInteger,
        "raybet_match_id": Text,
        "odds_id": Text,
        "odds_group_id": Text,
        "market_type": Text,
        "period": Text,
        "side": Text,
        "line": Float,
        "outcome_key": Text,
        "price": Float,
        "status": Text,
        "source_observed_at": DateTime,
        "evidence_hash": String,
        "observed_at": DateTime,
        "created_at": DateTime,
    },
    "stream_observations_v2": {
        "observation_id": BigInteger,
        "raybet_match_id": Text,
        "available": SmallInteger,
        "source": Text,
        "error_code": Text,
        "observed_at": DateTime,
        "created_at": DateTime,
    },
    "vision_observations_v2": {
        "observation_id": BigInteger,
        "raybet_match_id": Text,
        "map_number": Integer,
        "game_time_seconds": Integer,
        "radiant_networth": BigInteger,
        "dire_networth": BigInteger,
        "networth_advantage_side": Text,
        "networth_advantage_min": BigInteger,
        "networth_advantage_max": BigInteger,
        "radiant_kills": Integer,
        "dire_kills": Integer,
        "is_paused": Boolean,
        "confidence": Float,
        "acceptance": Text,
        "frame_sha256": String,
        "captured_at": DateTime,
        "created_at": DateTime,
    },
    "rosh_analyses_v2": {
        "analysis_id": BigInteger,
        "raybet_match_id": Text,
        "map_number": Integer,
        "draft_version": Integer,
        "formula_version": Text,
        "relative_advantage_score": Float,
        "radiant_score": Float,
        "dire_score": Float,
        "advantage_side": Text,
        "confidence": Float,
        "scoring_mode": Text,
        "player_coverage_count": Integer,
        "source_week": BigInteger,
        "cache_week_start": BigInteger,
        "source_observed_at": DateTime,
        "factors_json": JSON,
        "source_ref_json": JSON,
        "input_hash": String,
        "evidence_hash": String,
        "analyzed_at": DateTime,
        "created_at": DateTime,
    },
    "strategy_recommendations_v2": {
        "recommendation_id": BigInteger,
        "raybet_match_id": Text,
        "map_number": Integer,
        "strategy_version": Text,
        "action": Text,
        "recommended_side": Text,
        "market_type": Text,
        "minimum_price": Float,
        "observed_price": Float,
        "model_probability": Float,
        "market_probability": Float,
        "edge": Float,
        "confidence": Float,
        "risk_level": Text,
        "reasons_json": JSON,
        "warnings_json": JSON,
        "context_ref_json": JSON,
        "context_hash": String,
        "decided_at": DateTime,
        "created_at": DateTime,
    },
    "postmatch_results_v2": {
        "result_id": BigInteger,
        "raybet_match_id": Text,
        "map_number": Integer,
        "draft_version": Integer,
        "status": Text,
        "winner_side": Text,
        "raybet_winner_side": Text,
        "opendota_winner_side": Text,
        "dota_match_id": BigInteger,
        "duration_seconds": Integer,
        "radiant_kills": Integer,
        "dire_kills": Integer,
        "blockers_json": JSON,
        "raybet_evidence_hash": String,
        "opendota_evidence_hash": String,
        "input_hash": String,
        "observed_at": DateTime,
        "created_at": DateTime,
    },
    "strategy_evaluations_v2": {
        "evaluation_id": BigInteger,
        "recommendation_id": BigInteger,
        "result_id": BigInteger,
        "dota_match_id": BigInteger,
        "final_winner_side": Text,
        "recommendation_correct": Boolean,
        "closing_price": Float,
        "maximum_favorable_price": Float,
        "maximum_adverse_price": Float,
        "result_json": JSON,
        "evaluated_at": DateTime,
        "created_at": DateTime,
    },
    "worker_health_v2": {
        "component": Text,
        "status": Text,
        "heartbeat_at": DateTime,
        "last_success_at": DateTime,
        "last_error_at": DateTime,
        "error_code": Text,
        "details_json": JSON,
    },
}

APPEND_ONLY_TRIGGERS = {
    "live_draft_mappings": "live_draft_mappings_append_only",
    "live_game_snapshots": "live_game_snapshots_append_only",
}
RUNTIME_APPEND_ONLY_TRIGGERS = {
    "team_identity_mappings_v2": "team_identity_mappings_v2_append_only",
    "match_state_snapshots_v2": "match_state_snapshots_v2_append_only",
    "prematch_odds_snapshots_v2": "prematch_odds_snapshots_v2_append_only",
    "stream_observations_v2": "stream_observations_v2_append_only",
    "vision_observations_v2": "vision_observations_v2_append_only",
    "rosh_analyses_v2": "rosh_analyses_v2_append_only",
    "strategy_recommendations_v2": "strategy_recommendations_v2_append_only",
    "postmatch_results_v2": "postmatch_results_v2_append_only",
    "strategy_evaluations_v2": "strategy_evaluations_v2_append_only",
}
REQUIRED_UNIQUE_CONSTRAINTS = {
    "odds_snapshots": frozenset({"raybet_match_id", "odds_id", "received_at"}),
}


@dataclass(frozen=True, slots=True)
class ColumnInventory:
    name: str
    type: str
    nullable: bool
    primary_key: bool


@dataclass(frozen=True, slots=True)
class IndexInventory:
    name: str
    columns: tuple[str, ...]
    unique: bool


@dataclass(frozen=True, slots=True)
class TableInventory:
    name: str
    columns: tuple[ColumnInventory, ...]
    indexes: tuple[IndexInventory, ...]


@dataclass(frozen=True, slots=True)
class SchemaInventory:
    database: str
    dialect: str
    server_version: str
    read_only: bool
    tables: tuple[TableInventory, ...]
    views: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PreflightCheck:
    code: str
    status: Literal["pass", "fail"]
    message: str
    details: dict[str, Any]


@dataclass(frozen=True, slots=True)
class PreflightReport:
    ready: bool
    required_revision: str | None
    checks: tuple[PreflightCheck, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SchemaPreflightError(RuntimeError):
    def __init__(self, report: PreflightReport) -> None:
        self.report = report
        failed = [check.code for check in report.checks if check.status == "fail"]
        super().__init__(f"schema preflight failed: {', '.join(failed)}")


def inventory_schema(bind: Engine | Connection) -> SchemaInventory:
    inspector = inspect(bind)
    table_names = sorted(inspector.get_table_names(schema="public"))
    tables = []
    for table_name in table_names:
        primary_key = set(
            inspector.get_pk_constraint(table_name, schema="public").get(
                "constrained_columns"
            )
            or ()
        )
        columns = tuple(
            ColumnInventory(
                name=str(column["name"]),
                type=str(column["type"]),
                nullable=bool(column["nullable"]),
                primary_key=str(column["name"]) in primary_key,
            )
            for column in inspector.get_columns(table_name, schema="public")
        )
        indexes = tuple(
            IndexInventory(
                name=str(index["name"]),
                columns=tuple(
                    str(column)
                    for column in (index.get("column_names") or ())
                    if column is not None
                ),
                unique=bool(index.get("unique", False)),
            )
            for index in inspector.get_indexes(table_name, schema="public")
        )
        tables.append(TableInventory(name=table_name, columns=columns, indexes=indexes))

    with _connection(bind) as connection:
        metadata = (
            connection.execute(
                text(
                    """
                SELECT
                    current_database() AS database,
                    current_setting('server_version') AS server_version,
                    current_setting('transaction_read_only') = 'on' AS read_only
                """
                )
            )
            .mappings()
            .one()
        )
    return SchemaInventory(
        database=str(metadata["database"]),
        dialect=inspector.dialect.name,
        server_version=str(metadata["server_version"]),
        read_only=bool(metadata["read_only"]),
        tables=tuple(tables),
        views=tuple(sorted(inspector.get_view_names(schema="public"))),
    )


def run_preflight(
    bind: Engine | Connection,
    *,
    require_dli_revision: bool = True,
) -> PreflightReport:
    inspector = inspect(bind)
    checks: list[PreflightCheck] = []

    checks.append(
        _check(
            "database.postgresql",
            inspector.dialect.name == "postgresql",
            "database dialect is PostgreSQL",
            {"dialect": inspector.dialect.name},
        )
    )
    with _connection(bind) as connection:
        read_only = bool(
            connection.execute(
                text("SELECT current_setting('transaction_read_only') = 'on'")
            ).scalar_one()
        )
        checks.append(
            _check(
                "database.writable",
                not read_only,
                "database connection is writable",
                {"read_only": read_only},
            )
        )

        timestamp_parser_exists = bool(
            connection.execute(
                text(
                    """
                    SELECT to_regprocedure(
                        'public.live_text_timestamp_utc(text)'
                    ) IS NOT NULL
                    """
                )
            ).scalar_one()
        )
        checks.append(
            _check(
                "schema.function.live_text_timestamp_utc",
                timestamp_parser_exists,
                "legacy timestamp parser required by causal reads is available",
                {"signature": "public.live_text_timestamp_utc(text)"},
            )
        )

        table_names = set(inspector.get_table_names(schema="public"))
        for table_name, required_columns in REQUIRED_COLUMNS.items():
            exists = table_name in table_names
            checks.append(
                _check(
                    f"schema.table.{table_name}",
                    exists,
                    f"required table {table_name} exists",
                    {},
                )
            )
            if not exists:
                continue
            reflected = {
                str(column["name"]): column["type"]
                for column in inspector.get_columns(table_name, schema="public")
            }
            missing = sorted(set(required_columns) - set(reflected))
            incompatible = sorted(
                column_name
                for column_name, expected_type in required_columns.items()
                if column_name in reflected
                and not _compatible_type(reflected[column_name], expected_type)
            )
            checks.append(
                _check(
                    f"schema.columns.{table_name}",
                    not missing and not incompatible,
                    f"required columns for {table_name} are compatible",
                    {"missing": missing, "incompatible": incompatible},
                )
            )

        if require_dli_revision:
            for table_name, required_columns in RUNTIME_REQUIRED_COLUMNS.items():
                exists = table_name in table_names
                checks.append(
                    _check(
                        f"schema.table.{table_name}",
                        exists,
                        f"required DLI table {table_name} exists",
                        {},
                    )
                )
                if not exists:
                    continue
                reflected = {
                    str(column["name"]): column["type"]
                    for column in inspector.get_columns(table_name, schema="public")
                }
                missing = sorted(set(required_columns) - set(reflected))
                incompatible = sorted(
                    column_name
                    for column_name, expected_type in required_columns.items()
                    if column_name in reflected
                    and not _compatible_type(reflected[column_name], expected_type)
                )
                checks.append(
                    _check(
                        f"schema.columns.{table_name}",
                        not missing and not incompatible,
                        f"required columns for {table_name} are compatible",
                        {"missing": missing, "incompatible": incompatible},
                    )
                )

        for table_name, required_unique_columns in REQUIRED_UNIQUE_CONSTRAINTS.items():
            unique_column_sets: set[frozenset[str]] = set()
            if table_name in table_names:
                reflected_constraints = inspector.get_unique_constraints(
                    table_name, schema="public"
                )
                unique_column_sets = {
                    frozenset(str(column) for column in constraint["column_names"])
                    for constraint in reflected_constraints
                    if constraint.get("column_names")
                }
            checks.append(
                _check(
                    f"schema.unique.{table_name}",
                    required_unique_columns in unique_column_sets,
                    f"idempotency constraint for {table_name} is installed",
                    {"required_columns": sorted(required_unique_columns)},
                )
            )

        legacy_version_exists = LEGACY_VERSION_TABLE in table_names
        checks.append(
            _check(
                "migration.legacy_version_present",
                legacy_version_exists,
                "legacy Alembic history remains present and separate",
                {"table": LEGACY_VERSION_TABLE},
            )
        )

        timestamp_function_exists = bool(
            connection.execute(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_proc AS procedure
                        JOIN pg_namespace AS namespace
                          ON namespace.oid = procedure.pronamespace
                        WHERE namespace.nspname = 'public'
                          AND procedure.proname = 'live_text_timestamp_utc'
                          AND pg_get_function_identity_arguments(procedure.oid)
                              = 'value text'
                    )
                    """
                )
            ).scalar_one()
        )
        checks.append(
            _check(
                "schema.function.live_text_timestamp_utc",
                timestamp_function_exists,
                "legacy text timestamps have the required UTC conversion function",
                {},
            )
        )

        triggers = _append_only_triggers(connection)
        for table_name, trigger_name in APPEND_ONLY_TRIGGERS.items():
            checks.append(
                _check(
                    f"schema.append_only.{table_name}",
                    trigger_name in triggers.get(table_name, set()),
                    f"append-only trigger for {table_name} is installed",
                    {"required_trigger": trigger_name},
                )
            )
        if require_dli_revision:
            for table_name, trigger_name in RUNTIME_APPEND_ONLY_TRIGGERS.items():
                checks.append(
                    _check(
                        f"schema.append_only.{table_name}",
                        trigger_name in triggers.get(table_name, set()),
                        f"append-only trigger for {table_name} is installed",
                        {"required_trigger": trigger_name},
                    )
                )

        conflicting_writers = tuple(_active_writer_applications(connection))
        checks.append(
            _check(
                "runtime.no_active_legacy_writers",
                not conflicting_writers,
                "no other session currently holds write locks on reused live tables",
                {"active_writers": conflicting_writers},
            )
        )

        if require_dli_revision:
            revision = None
            if DLI_VERSION_TABLE in table_names:
                revision = connection.execute(
                    text(f"SELECT version_num FROM {DLI_VERSION_TABLE}")
                ).scalar_one_or_none()
            checks.append(
                _check(
                    "migration.dli_revision",
                    revision == DLI_REVISION,
                    "DLI migration history is at the adopted revision",
                    {"actual": revision, "required": DLI_REVISION},
                )
            )

    return PreflightReport(
        ready=all(check.status == "pass" for check in checks),
        required_revision=DLI_REVISION if require_dli_revision else None,
        checks=tuple(checks),
    )


def assert_adoptable_schema(connection: Connection) -> None:
    report = run_preflight(connection, require_dli_revision=False)
    if not report.ready:
        raise SchemaPreflightError(report)


def assert_runtime_schema(bind: Engine | Connection) -> None:
    report = run_preflight(bind, require_dli_revision=True)
    if not report.ready:
        raise SchemaPreflightError(report)


def _check(
    code: str,
    passed: bool,
    message: str,
    details: dict[str, Any],
) -> PreflightCheck:
    return PreflightCheck(
        code=code,
        status="pass" if passed else "fail",
        message=message,
        details=details,
    )


def _compatible_type(actual: Any, expected: ExpectedType) -> bool:
    if expected is Float:
        return isinstance(actual, Float)
    if expected in (Integer, BigInteger, SmallInteger):
        return isinstance(actual, expected)
    if expected in (String, Text):
        return isinstance(actual, String)
    return isinstance(actual, expected)


def _append_only_triggers(connection: Connection) -> dict[str, set[str]]:
    rows = connection.execute(
        text(
            """
            SELECT relation.relname AS table_name, trigger.tgname AS trigger_name
            FROM pg_trigger AS trigger
            JOIN pg_class AS relation ON relation.oid = trigger.tgrelid
            JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
            WHERE namespace.nspname = 'public'
              AND NOT trigger.tgisinternal
              AND relation.relname IN (
                  'live_draft_mappings',
                  'live_game_snapshots',
                  'stream_observations_v2',
                  'vision_observations_v2',
                  'rosh_analyses_v2',
                  'strategy_recommendations_v2',
                  'postmatch_results_v2',
                  'strategy_evaluations_v2'
                  ,'team_identity_mappings_v2'
                  ,'match_state_snapshots_v2'
                  ,'prematch_odds_snapshots_v2'
              )
            """
        )
    ).mappings()
    result: dict[str, set[str]] = {}
    for row in rows:
        result.setdefault(str(row["table_name"]), set()).add(str(row["trigger_name"]))
    return result


def _active_writer_applications(connection: Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        text(
            """
            SELECT DISTINCT
                activity.pid,
                COALESCE(NULLIF(activity.application_name, ''), 'unknown')
                    AS application_name
            FROM pg_locks AS lock
            JOIN pg_class AS relation ON relation.oid = lock.relation
            JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
            JOIN pg_stat_activity AS activity ON activity.pid = lock.pid
            WHERE namespace.nspname = 'public'
              AND relation.relname IN (
                  'raybet_matches',
                  'odds_snapshots',
                  'live_draft_mappings',
                  'live_game_snapshots'
              )
              AND lock.mode IN (
                  'RowExclusiveLock',
                  'ShareRowExclusiveLock',
                  'ExclusiveLock',
                  'AccessExclusiveLock'
              )
              AND lock.granted
              AND activity.pid <> pg_backend_pid()
            ORDER BY activity.pid
            """
        )
    ).mappings()
    return [
        {"pid": int(row["pid"]), "application_name": str(row["application_name"])}
        for row in rows
    ]


class _ConnectionContext:
    def __init__(self, bind: Engine | Connection) -> None:
        self._bind = bind
        self._connection: Connection | None = None

    def __enter__(self) -> Connection:
        if isinstance(self._bind, Connection):
            return self._bind
        self._connection = self._bind.connect()
        return self._connection

    def __exit__(self, *_: object) -> None:
        if self._connection is not None:
            self._connection.close()


def _connection(bind: Engine | Connection) -> _ConnectionContext:
    return _ConnectionContext(bind)
