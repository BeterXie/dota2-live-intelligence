# Database adoption

## Authority

PostgreSQL is the sole runtime data authority. `DATABASE_URL` is required, must name a PostgreSQL database through the `postgresql+psycopg` driver, and is used by the API, scripts, Alembic, and integration tests. There is no SQLite runtime path.

The project connects to the existing `dota2_predictor` database in normal operation. It does not export/import historical data, clone the schema, or treat the disposable Compose database as a production authority.

## Migration isolation

Alembic is configured with `version_table="dli_alembic_version"`. The legacy project's `alembic_version` remains present and unchanged.

Current head:

```text
0001_adopt_existing_postgres
```

Revision 0001 performs a fail-closed adoption preflight. When that check passes, Alembic records the revision in `dli_alembic_version`. The revision does not copy the legacy history, create replacement legacy tables, rewrite historical rows, or own a destructive downgrade.

The migration currently creates no V2 business table. Strategy recommendations, evaluations, R.O.S.H. analyses, Vision V2 observations, and worker-health V2 tables remain future work.

## Required adopted schema

The preflight requires compatible columns in these existing tables:

| Table | Required columns |
|---|---|
| `matches` | `match_id`, `radiant_team_id`, `dire_team_id`, `start_time` |
| `teams` | `team_id`, `name`, `tag`, `logo_url` |
| `heroes` | `hero_id`, `localized_name`, `primary_attr`, `attack_type`, `roles` |
| `raybet_matches` | `raybet_match_id`, `tournament`, `team_one`, `team_two`, `scheduled_at`, `best_of`, `status`, `updated_at` |
| `odds_snapshots` | `id`, `raybet_match_id`, `odds_group_id`, `received_at`, `price`, `market_type`, `period`, `side`, `outcome_key`, `status`, `supported` |
| `live_draft_mappings` | `raybet_match_id`, `map_number`, `version`, `team_id`, `side`, `position`, `hero_id`, `is_locked`, `created_at` |
| `live_game_snapshots` | `snapshot_id`, `raybet_match_id`, `map_number`, `game_time_seconds`, `radiant_networth`, `dire_networth`, `source`, `captured_at` |

The check also requires:

- PostgreSQL rather than another SQL dialect;
- a writable connection;
- the legacy `live_text_timestamp_utc(text)` parser used by causal reads;
- the legacy `alembic_version` table;
- the existing `public.live_text_timestamp_utc(value text)` compatibility function used to read legacy text timestamps as UTC-aware values;
- `live_draft_mappings_append_only` on `live_draft_mappings`;
- `live_game_snapshots_append_only` on `live_game_snapshots`;
- no other session holding a write lock on the reused live tables;
- `dli_alembic_version` at `0001_adopt_existing_postgres` for runtime readiness.

Missing or incompatible requirements are reported as stable JSON check codes by `scripts.verify_migration_readiness` and prevent the API from starting.

## Current access paths

- `MatchRepository` reads `raybet_matches` with bounded pagination, an explicit `as_of` cutoff, and a `live` compatibility filter that accepts the legacy RayBet status `2` without exposing that transport detail to the UI.
- `OddsRepository` reads `odds_snapshots`, only accepts supported outcomes, and selects the latest complete outcome group available at `as_of`.
- Narrow repositories for `matches`, `teams`, and `heroes` exist for the current migration foundation; they are not exposed as standalone API routes in this slice.
- The current API has no normal business write path. Only Alembic writes the independent DLI revision record.

The application never exposes a database connection to route or frontend code. SQL uses bound parameters or SQLAlchemy expressions.

## Safe commands

Set `DATABASE_URL`, then run inventory before migration:

```powershell
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
& $python -m scripts.inspect_existing_schema
if ($LASTEXITCODE -ne 0) { throw "schema inventory failed with exit code $LASTEXITCODE" }
```

Adopt and verify:

```powershell
& $python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade failed with exit code $LASTEXITCODE" }

& $python -m scripts.verify_migration_readiness
if ($LASTEXITCODE -ne 0) { throw "schema preflight failed with exit code $LASTEXITCODE" }
```

Do not use `alembic stamp` to bypass adoption checks. Do not drop, truncate, rename, or rewrite legacy tables, and do not alter the legacy version record.
