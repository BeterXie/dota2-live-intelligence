# Database adoption

## Authority

PostgreSQL is the sole runtime data authority. `DATABASE_URL` is required, must name a PostgreSQL database through the `postgresql+psycopg` driver, and is used by the API, scripts, Alembic, and integration tests. There is no SQLite runtime path.

The project connects to the existing `dota2_predictor` database in normal operation. It does not export/import historical data, clone the schema, or treat the disposable Compose database as a production authority.

## Migration isolation

Alembic is configured with `version_table="dli_alembic_version"`. The legacy project's `alembic_version` remains present and unchanged.

Current head:

```text
0011_draft_context_backfill
```

Revision 0001 performs a fail-closed adoption preflight. When that check passes, Alembic records the revision in `dli_alembic_version`. The revision does not copy the legacy history, create replacement legacy tables, rewrite historical rows, or own a destructive downgrade.

Revision 0002 creates the DLI-owned append-only `stream_observations_v2` table and its match/time index. It stores only safe availability observations; it has no URL, query, token, cookie, or payload column.

Revision 0003 creates append-only `vision_observations_v2`. It stores normalized clock, economy, optional kills/pause, confidence, `accepted` versus `display_only`, capture time, and a lowercase SHA-256 frame digest. It has no frame path, image, stream URL, or raw recognition payload.

Revision 0004 creates append-only `rosh_analyses_v2` with locked-draft identity, signed relative advantage, scoring mode, player coverage, source week/time, digest-only evidence references, and causal/idempotent keys. It deliberately does not contain stake multipliers, candidate hashes, parity profiles, or shadow-order fields.

Revision 0005 corrects the Vision economy contract to represent either exact team totals or a normalized advantage bucket. Bucket-only observations are always `display_only`; accepted observations require exact totals. The system never derives or fills team totals from an advantage bucket.

Revision 0006 creates append-only `strategy_recommendations_v2`. Each row records the strategy version, action, optional side and market values, confidence/risk, reasons, warnings, causal context references/hash, and decision time. Its idempotency key is match/map/version/context hash; the append-only trigger rejects updates and deletes. It contains recommendations only and has no order, stake, fill, or settlement fields.

Revision 0007 creates append-only `postmatch_results_v2` and `strategy_evaluations_v2`. Confirmed results record normalized RayBet/OpenDota winner agreement, exact map identity, safe evidence hashes, and observation time. Evaluations link one immutable recommendation to one confirmed result; they do not create order, fill, settlement, or notification rows.

Revision 0008 creates `worker_health_v2`, a mutable latest-state projection keyed by component. It contains heartbeat/success/error times, one stable error code, and bounded safe counters. Unlike historical observations and decisions, a heartbeat is intentionally updated in place.

Revision 0009 creates append-only `match_state_snapshots_v2` and `team_identity_mappings_v2`. Match snapshots keep phase, map, status, schedule, BO, team names, and RayBet team IDs together at one observation time. The migration backfills one safe baseline snapshot from each compatible `raybet_matches` projection row without copying `raw_json`. Team mappings version `canonical_team_id`, `raybet_team_id`, `opendota_team_id`, and `stratz_team_id` independently; corrections append later rows.

Revision 0010 creates append-only `prematch_odds_snapshots_v2`. It stores normalized complete pre-match groups and digest-only evidence. Live `odds_snapshots` remains the only odds source for `LiveMatchContext` and strategy.

Revision 0011 creates no table and mutates no legacy row. It appends match-state correction snapshots carrying RayBet team IDs already present in the safe legacy projection, then records only unambiguous strict/exact-name evidence as explicit RayBet-to-canonical crosswalk rows. Mapping observation time is migration time, so historical `as_of` reads before the backfill cannot see a mapping created later.

## Required adopted schema

The preflight requires compatible columns in these existing tables:

| Table | Required columns |
|---|---|
| `matches` | match/team identity, start time, winner, duration, score, and fetch time used by strict post-match reads |
| `match_players` | `match_id`, `account_id`, `player_slot`, `hero_id`, `is_radiant`, `team_id` for exact ten-hero identity and latest complete roster lookup |
| `teams` | `team_id`, `name`, `tag`, `logo_url` |
| `leagues` | `leagueid`, `name` for exact post-match tournament identity |
| `heroes` | `hero_id`, `localized_name`, `primary_attr`, `attack_type`, `roles`, `hero_key` |
| `raybet_matches` | `raybet_match_id`, `tournament`, `team_one`, `team_two`, `scheduled_at`, `best_of`, `status`, `live_url`, `raw_json`, `updated_at` |
| `odds_snapshots` | `id`, `raybet_match_id`, `odds_id`, `odds_group_id`, `received_at`, `price`, `status`, `market_type`, `period`, `side`, `line`, `outcome_key`, `supported`, `last_update`, `raw_json` |
| `live_draft_mappings` | `raybet_match_id`, `map_number`, `version`, `team_id`, `side`, `position`, `hero_id`, `is_locked`, `created_at` |
| `live_game_snapshots` | `snapshot_id`, `raybet_match_id`, `map_number`, `game_time_seconds`, `radiant_networth`, `dire_networth`, `source`, `captured_at` |
| `stream_observations_v2` | `observation_id`, `raybet_match_id`, `available`, `source`, `error_code`, `observed_at`, `created_at` |
| `vision_observations_v2` | `observation_id`, `raybet_match_id`, `map_number`, `game_time_seconds`, exact or bucketed economy fields, `radiant_kills`, `dire_kills`, `is_paused`, `confidence`, `acceptance`, `frame_sha256`, `captured_at`, `created_at` |
| `rosh_analyses_v2` | `analysis_id`, match/map/draft identity, formula/source timing, relative score, optional side scores, confidence/mode/coverage, factors/references, evidence/input hashes, `analyzed_at`, `created_at` |
| `strategy_recommendations_v2` | `recommendation_id`, match/map/version, action/side/market values, confidence/risk, reasons/warnings, causal context references/hash, `decided_at`, `created_at` |
| `postmatch_results_v2` | result identity/status, source winners, optional OpenDota match facts, blockers, digest-only evidence/input hashes, `observed_at`, `created_at` |
| `strategy_evaluations_v2` | recommendation/result identity, final winner, optional correctness/price diagnostics, safe result summary, `evaluated_at`, `created_at` |
| `worker_health_v2` | component/status, heartbeat/success/error times, stable error code, and safe details |
| `match_state_snapshots_v2` | snapshot/match identity, phase and RayBet match type, match/map/team/status fields, state hash, observation time |
| `team_identity_mappings_v2` | mapping identity, canonical/RayBet/OpenDota/STRATZ team IDs, source/actor/input hash, observation time |
| `prematch_odds_snapshots_v2` | normalized pre-match group/outcome values, source/receipt times, evidence hash |

The check also requires:

- PostgreSQL rather than another SQL dialect;
- a writable connection;
- the legacy `live_text_timestamp_utc(text)` parser used by causal reads;
- the legacy `alembic_version` table;
- the existing `public.live_text_timestamp_utc(value text)` compatibility function used to read legacy text timestamps as UTC-aware values;
- `live_draft_mappings_append_only` on `live_draft_mappings`;
- `live_game_snapshots_append_only` on `live_game_snapshots`;
- `stream_observations_v2_append_only` on `stream_observations_v2`;
- `vision_observations_v2_append_only` on `vision_observations_v2`;
- `rosh_analyses_v2_append_only` on `rosh_analyses_v2`;
- `strategy_recommendations_v2_append_only` on `strategy_recommendations_v2`;
- append-only triggers on `postmatch_results_v2` and `strategy_evaluations_v2`;
- append-only triggers on match-state snapshots, provider-team mappings, and pre-match odds;
- a unique constraint on `odds_snapshots(raybet_match_id, odds_id, received_at)` for idempotent retries;
- no other session holding a write lock on the reused live tables;
- `dli_alembic_version` at `0011_draft_context_backfill` for runtime readiness.

Missing or incompatible requirements are reported as stable JSON check codes by `scripts.verify_migration_readiness` and prevent the API from starting.

## Current access paths

- `MatchRepository` appends changed state to `match_state_snapshots_v2`, reads the latest snapshot at explicit `as_of`, and updates `raybet_matches` only as a compatibility projection. Its phase query distinguishes pre-match type 3 from live types 1/2 and correlates both with the same RayBet match ID.
- `TeamIdentityRepository` appends manual/verified mappings and resolves the latest pair at `as_of`. Domain and API contracts name all four ID namespaces explicitly; `live_draft_mappings.team_id` is treated only as its legacy storage name for `canonical_team_id`.
- `OddsRepository` reads `odds_snapshots`, only accepts supported outcomes, and selects the latest complete outcome group available at `as_of`.
- `PrematchOddsRepository` writes and reads only `prematch_odds_snapshots_v2`; no strategy repository reads this table.
- `StreamRepository` appends safe availability observations and reads the latest status at or before `as_of`; no repository method accepts or returns a stream URL.
- `DraftRepository` appends ten rows per version under a transaction-level advisory lock. A lock operation creates a subsequent locked version; existing draft rows are never updated.
- `RosterRepository` reads the latest complete five-player core roster available at explicit `as_of`. It uses compatible legacy role/name facts only when those optional tables exist and otherwise reports a labeled roster-order fallback; it never writes to legacy tables.
- `GameStateRepository` appends manual corrections to `live_game_snapshots` and selects causally at `as_of`, with `manual_correction` taking authority over Vision rows. Manual rows use confidence `1.0`, a null screenshot path, and a derived radiant-minus-dire net-worth lead.
- `VisionObservationRepository` writes normalized observations idempotently. Reusing a match/map/capture time with different normalized content fails instead of mutating the original row.
- `DraftRepository.latest_locked`, `GameStateRepository.latest_manual`, and `VisionObservationRepository.latest_accepted` provide the causal authority reads used by `LiveMatchContextBuilder`.
- `RoshAnalysisRepository` idempotently records analyses and reads only a matching locked draft version whose source and analysis times do not exceed `as_of`.
- `StrategyRecommendationRepository` idempotently appends one recommendation per match/map/version/context hash and provides bounded causal latest/history reads.
- `PostmatchRepository` matches only exact stored OpenDota facts, appends normalized reconciliation results, evaluates recommendations once, and serves narrow replay records.
- `HealthRepository` updates the latest heartbeat projection and exposes read-only component records; it contains no process-control operation.
- `WorkerLease` holds one PostgreSQL session advisory lock per component for the process lifetime; it prevents duplicate DLI worker instances without claiming a business row or introducing a supervisor.
- `GET /api/matches/{match_id}/maps/{map_number}/draft/context` returns the causal provider-mapped teams, roster/player candidates, and persisted hero catalog needed by the operator editor. It does not call an upstream service.
- `MatchRepository.upsert_observation` serializes state changes under a transaction advisory lock, rejects same-time content conflicts, ignores older observations, appends a causal snapshot, and then refreshes the legacy projection.
- `OddsRepository.insert_complete_group` atomically writes supported complete outcome groups and treats an exact observation retry as unchanged.
- API writes are limited to loopback-only manual draft and game-state endpoints; collector writes stay in standalone worker processes.

The reused game-state contract comes from legacy revision `20260801_0020`: maps are limited to 1–5, game time is non-negative, and source values are `vision` or `manual_correction`. The legacy monitor route and `live_betting.live_match_state` remain known readers/writers. DLI uses the same values and columns, does not update legacy rows, and relies on the existing append-only trigger. The reused table has no pause field, so pause observations require the later Vision V2 contract rather than overloading an existing column.

## Reused-table collector compatibility

The legacy definitions and write paths were checked in the old migration, `live_betting/storage.py`, and `live_betting/monitor.py`. Legacy readers in monitoring, strict mapping, Vision team-side lookup, and stream scripts also consume parts of `raybet_matches.raw_json`.

For rows touched by the new Match Collector, `raw_json` is deliberately replaced by a versioned minimal compatibility document containing match identity, phase, RayBet match type, schedule, BO/status, current map when explicit, and the exact two-team order with explicitly named RayBet IDs. It is not a full upstream payload and is not used for causal reads. Existing `live_url` values are not updated on conflict, while new rows use `NULL`; stream capability ownership remains outside these collectors. Live and pre-match odds stores likewise retain only normalized values, safe source time, and digest/minimal evidence.

Do not run the legacy and DLI Match/Odds writers concurrently. Consumers that require fields outside the minimal documents must migrate to a narrow repository. The process-local resolver independently refreshes capabilities and never reads `raybet_matches.live_url` as authority.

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
