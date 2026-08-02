# Dota 2 Live Intelligence

`dota2-live-intelligence` is the new operator-facing system for Dota 2 live data and explainable decision support. This repository is a clean migration target, not a copy of the retired offline prediction, event-intelligence, shadow-order, settlement, notification, or governance systems. It never exposes a real-money betting endpoint.

The current implementation completes stages 2–4 and the code deliverables for stage 5: standalone collectors/workers, causal live context, STRATZ-backed R.O.S.H., deterministic recommendations, dual-source post-match reconciliation/evaluation, and an operator workspace with replay. Recommendations never invoke an order path. Live cutover and one-series acceptance remain deployment actions.

## Runtime authority and safety

- `DATABASE_URL` is the only runtime database authority and must use `postgresql+psycopg`.
- The project reuses the existing PostgreSQL database; it does not copy historical data or provide SQLite fallback.
- New migrations use `dli_alembic_version`. The legacy `alembic_version` table is required and is never updated, deleted, or replaced by this project.
- Revision `0001_adopt_existing_postgres` validates the adopted schema and records only the independent DLI revision. It does not copy legacy migration history or rewrite legacy business tables.
- Revisions `0002` and `0003` add DLI-owned append-only stream-status and Vision-observation tables; neither stores a signed stream URL or raw frame.
- Revisions `0004`–`0006` add append-only R.O.S.H. analyses, correct the exact-versus-bucket Vision economy contract, and add replayable strategy recommendations.
- Revision `0007` adds append-only post-match results and recommendation evaluations.
- Revision `0008` adds the mutable, minimal worker-health projection.
- Revision `0009` adds append-only causal match-state snapshots and explicit canonical/RayBet/OpenDota/STRATZ team identity mappings.
- Revision `0010` adds isolated append-only pre-match odds. These rows never enter live strategy reads.
- Revision `0011` appends corrected legacy match-state observations with explicit RayBet team IDs and backfills only unambiguous strict/exact-name mappings into the provider crosswalk. It never updates legacy rows or equates provider namespaces.
- The API runs the schema preflight before serving requests and fails closed if the database is incompatible or unsafe.

See [database details](docs/database.md) before pointing the project at a reused database.

## Prerequisites

- PowerShell Core 7
- Python 3.11 or newer
- Node.js 20 or newer and npm (CI uses Node.js 24)
- Access to the existing PostgreSQL database

The application reads the process environment directly; it does not automatically load `.env` files. `.env.template` is a sanitized reference only.

## Backend setup

Run these commands from the repository root in PowerShell 7:

```powershell
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "venv creation failed with exit code $LASTEXITCODE" }

$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed with exit code $LASTEXITCODE" }

& $python -m pip install -e '.[dev]'
if ($LASTEXITCODE -ne 0) { throw "backend dependency installation failed with exit code $LASTEXITCODE" }

$env:DATABASE_URL = 'postgresql+psycopg://dota2:dota2_local@localhost:5432/dota2_predictor'
```

Inspect the existing schema, adopt it with the isolated migration, and verify runtime readiness:

```powershell
& $python -m scripts.inspect_existing_schema
if ($LASTEXITCODE -ne 0) { throw "schema inventory failed with exit code $LASTEXITCODE" }

& $python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade failed with exit code $LASTEXITCODE" }

& $python -m scripts.verify_migration_readiness
if ($LASTEXITCODE -ne 0) { throw "schema preflight failed with exit code $LASTEXITCODE" }
```

Start the loopback-only development API:

```powershell
& $python -m app.main
if ($LASTEXITCODE -ne 0) { throw "API exited with code $LASTEXITCODE" }
```

The implemented endpoint is:

```text
GET /api/matches?status=live&limit=50&offset=0&as_of=<UTC timestamp>
GET /api/matches?status=prematch&limit=50&offset=0&as_of=<UTC timestamp>
GET /api/matches/{match_id}?as_of=<UTC timestamp>
GET /api/matches/{match_id}/maps/{map_number}?as_of=<UTC timestamp>
GET /api/matches/{match_id}/maps/{map_number}/draft?as_of=<UTC timestamp>
GET /api/matches/{match_id}/maps/{map_number}/draft/context?as_of=<UTC timestamp>
POST /api/matches/{match_id}/maps/{map_number}/draft
POST /api/matches/{match_id}/maps/{map_number}/draft/lock
GET /api/matches/{match_id}/maps/{map_number}/game-state?as_of=<UTC timestamp>
POST /api/matches/{match_id}/maps/{map_number}/game-state/corrections
POST /api/team-identities
GET /api/matches/{match_id}/maps/{map_number}/rosh?as_of=<UTC timestamp>
POST /api/matches/{match_id}/maps/{map_number}/rosh/run
GET /api/matches/{match_id}/maps/{map_number}/strategy/latest?as_of=<UTC timestamp>
GET /api/matches/{match_id}/maps/{map_number}/strategy/history?as_of=<UTC timestamp>&limit=50
GET /api/strategy/history?as_of=<UTC timestamp>&limit=50&offset=0
POST /api/matches/{match_id}/maps/{map_number}/strategy/evaluate?as_of=<UTC timestamp>
GET /api/replay?limit=50&offset=0
GET /api/replay/{match_id}/maps/{map_number}
GET /api/health
GET /api/health/components
```

These return paginated summaries or one map-specific detail with the latest complete odds group, safe stream availability, source/freshness metadata, and readiness blockers. Signed stream URLs are never serialized.

The operator UI exposes five working task views: live match input and decisions, pre-match odds and same-match linkage, confirmed post-match replay, global persisted strategy history, and worker health. Empty replay or strategy history is a valid formal-data state and is shown explicitly instead of disabling navigation.

## RayBet collectors

Run one safe collection cycle first:

```powershell
& $python -m workers.match_collector --once
if ($LASTEXITCODE -ne 0) { throw "Match Collector failed with exit code $LASTEXITCODE" }

& $python -m workers.odds_collector --once
if ($LASTEXITCODE -ne 0) { throw "Odds Collector failed with exit code $LASTEXITCODE" }
```

Run continuous workers as separate deployment processes:

```powershell
& $python -m workers.match_collector --interval 30
if ($LASTEXITCODE -ne 0) { throw "Match Collector exited with code $LASTEXITCODE" }

& $python -m workers.odds_collector --interval 8
if ($LASTEXITCODE -ne 0) { throw "Odds Collector exited with code $LASTEXITCODE" }
```

The Match Collector reads RayBet pre-match type 3 and live types 1/2. It appends a normalized state snapshot whenever phase, map, team, schedule, BO, or status changes, while retaining `raybet_matches` only as the legacy compatibility projection. The Odds Collector reads both phases from those causal snapshots: pre-match groups go only to `prematch_odds_snapshots_v2`, while live groups continue to use `odds_snapshots`. The same RayBet match ID links both phases without allowing pre-match transport into live strategy. Both workers run database preflight before collection, isolate request/match failures, use bounded in-memory backoff, and emit JSON logs without payloads or credentials.

The reused tables retain their legacy text-column contract. `raybet_matches.raw_json` and `odds_snapshots.raw_json` receive only minimal normalized evidence. Complete supported outcome groups are written atomically, transport receipt time remains `received_at`, provider `last_update` is normalized separately, and signed stream URLs are never persisted or logged.

`StreamResolver` refreshes an allowlisted HTTPS HLS capability from the RayBet odds response and keeps it only in its instance cache for a short TTL. The append-only `stream_observations_v2` table records availability, source, observation time, and a stable error code without any URL field. The Vision worker consumes the capability in-process; it is never a public route.

Manual provider-team mapping writes are loopback-only and explicitly record `canonical_team_id`, `raybet_team_id`, `opendota_team_id`, and `stratz_team_id`. Corrections append a later mapping; provider IDs are never compared across namespaces.

Manual draft writes are loopback-only. Draft/API fields use `canonical_team_id`; the reused `live_draft_mappings.team_id` column remains a compatibility storage column for that canonical value. Saving validates exactly ten globally unique heroes, positions 1–5 per side, one distinct canonical team per side, and unique non-null players. Every save appends a new version; locking appends a locked copy and never updates the draft it supersedes.

The draft-context read resolves RayBet team IDs only through the causal provider crosswalk, then reads the latest complete historical roster available at `as_of`. Existing positional-role and safe player-name facts are compatibility inputs when present; otherwise the UI labels its deterministic roster-order fallback. The operator chooses heroes from the persisted hero catalog, can correct player selection and swap sides, and never types or interchanges provider team IDs.

Manual game-state correction writes are also loopback-only and append to the reused `live_game_snapshots` contract. They record non-negative clock, economy, optional kills, derived net-worth lead, source `manual_correction`, confidence `1.0`, no screenshot path, and an operator label. Causal reads return the authoritative manual correction when one exists at `as_of`; no row is updated or deleted.

R.O.S.H. runs are loopback-only and require the latest manual draft to be locked. The STRATZ client performs the three verified lineup requests with bounded 429/5xx retry, uses player adjustment only with 10/10 player-stat coverage, and persists only normalized scores, timing, factors, and SHA-256 evidence references. Missing `STRATZ_API_TOKEN` blocks new runs without blocking causal reads of existing analyses. No token, authorization header, GraphQL payload, probability, stake, or order is persisted or returned.

Strategy evaluation is deterministic at `live-strategy/1.0.0` and consumes only a persisted causal `LiveMatchContext`. Match metadata comes from the latest snapshot at `as_of`, and canonical-to-RayBet mapping is required before a draft side can select a market outcome. Input blockers produce `no_action`, conflicting directions produce `avoid`, and an aligned direction without a calibrated model remains `observe`. This first version is observation-only: it does not emit `consider_bet`, model probability, edge, minimum price, stake, or order. R.O.S.H. scores are never converted into those values. Manual evaluation is loopback-only; normal evaluation runs in the standalone Strategy worker.

Run the Strategy worker once or continuously:

```powershell
& $python -m workers.strategy --once
if ($LASTEXITCODE -ne 0) { throw "Strategy worker failed with exit code $LASTEXITCODE" }

& $python -m workers.strategy --interval 5
if ($LASTEXITCODE -ne 0) { throw "Strategy worker exited with code $LASTEXITCODE" }
```

Run post-match reconciliation once or continuously:

```powershell
& $python -m workers.postmatch --once
if ($LASTEXITCODE -ne 0) { throw "Postmatch worker failed with exit code $LASTEXITCODE" }

& $python -m workers.postmatch --interval 60
if ($LASTEXITCODE -ne 0) { throw "Postmatch worker exited with code $LASTEXITCODE" }
```

The Postmatch worker considers only maps with persisted recommendations. It requires an explicit settled RayBet winner group, locked draft-side identity, and exactly one schedule/tournament/team-name/ten-hero OpenDota match. It first checks reused core tables, then performs a bounded exact OpenDota lookup and insert-only core ingestion. Missing facts remain pending; ambiguity or winner disagreement is a conflict. Confirmed results evaluate recommendations idempotently without creating orders or settlement records.

## Vision worker

Run a bounded capture/recognition cycle after the Match Collector has stored an explicit current map:

```powershell
& $python -m workers.vision --once --layout standard_dota_hud_1080p
if ($LASTEXITCODE -ne 0) { throw "Vision worker failed with exit code $LASTEXITCODE" }
```

Run continuously as a separate deployment process:

```powershell
& $python -m workers.vision --interval 5 --layout standard_dota_hud_1080p
if ($LASTEXITCODE -ne 0) { throw "Vision worker exited with code $LASTEXITCODE" }
```

Supported explicit layouts are `standard_dota_hud_1080p`, `epl_masters_live_1080p`, and `wxc_gotf_2026_live_1080p`. Each match is isolated. The worker resolves an allowlisted HLS URL process-locally, confirms two compatible frames, rejects black/replay frames, and hashes frame pixels plus shape/dtype. It never persists a frame, frame path, signed URL, or raw OCR output.

The verified legacy HUD exposes a net-worth advantage bucket rather than exact team totals. These observations persist as `display_only` with clock and optional kills; the system never invents team totals. Pause remains `None` because a repeated clock cannot distinguish a paused game from a frozen stream. Only a future recognizer that supplies exact totals at confidence `0.9` or greater can create an accepted Vision state for strategy context.

The selected-map workspace exposes both manual inputs. Draft positions are fixed at 1–5 per side, teams are supplied by explicit identity mappings, heroes are selected from the catalog, and the latest causal roster pre-fills player/position choices. Duplicate heroes and non-null players are rejected before submission, and locked versions are visually distinct. The game-state editor appends clock, economy, and optional kills and labels the resulting manual/Vision source and confidence.

## Frontend setup

Keep the API running, then use a second PowerShell 7 session from the repository root:

```powershell
$frontend = Join-Path (Get-Location) 'frontend'
Push-Location -LiteralPath $frontend
npm ci
if ($LASTEXITCODE -ne 0) { throw "npm ci failed with exit code $LASTEXITCODE" }

npm run dev
if ($LASTEXITCODE -ne 0) { throw "frontend development server exited with code $LASTEXITCODE" }
```

Vite serves the UI at `http://127.0.0.1:5173` and proxies `/api` to the loopback API on port 8000.

## Verification

Backend:

```powershell
& $python -m ruff check app migrations scripts tests vision workers
if ($LASTEXITCODE -ne 0) { throw "ruff failed with exit code $LASTEXITCODE" }

& $python -m mypy app scripts vision workers
if ($LASTEXITCODE -ne 0) { throw "mypy failed with exit code $LASTEXITCODE" }

& $python -m pytest -q -m 'not postgres'
if ($LASTEXITCODE -ne 0) { throw "backend tests failed with exit code $LASTEXITCODE" }
```

The `postgres-integration` Compose profile provides only a disposable PostgreSQL management connection for integration tests; it is not a replacement runtime database:

```powershell
docker compose --profile integration up -d --wait postgres-integration
if ($LASTEXITCODE -ne 0) { throw "integration PostgreSQL startup failed with exit code $LASTEXITCODE" }

$env:DATABASE_URL = 'postgresql+psycopg://dli_test:dli_test@localhost:55432/dli_test'
& $python -m pytest -q -m postgres
if ($LASTEXITCODE -ne 0) { throw "PostgreSQL integration tests failed with exit code $LASTEXITCODE" }

docker compose --profile integration down
if ($LASTEXITCODE -ne 0) { throw "integration PostgreSQL shutdown failed with exit code $LASTEXITCODE" }
```

Frontend:

```powershell
$frontend = Join-Path (Get-Location) 'frontend'
Push-Location -LiteralPath $frontend
npm test -- --run
if ($LASTEXITCODE -ne 0) { throw "frontend tests failed with exit code $LASTEXITCODE" }

npm run build
if ($LASTEXITCODE -ne 0) { throw "frontend build failed with exit code $LASTEXITCODE" }
```

GitHub Actions runs the same backend quality checks, PostgreSQL integration tests, frontend tests/build, and a Gitleaks secret scan.

## Current limitations

- The Vision worker captures HLS frames and recognizes explicit supported HUD layouts. Current verified economy evidence is bucket-only and therefore diagnostic/display-only; exact team-total recognition fixtures are still absent.
- STRATZ R.O.S.H. transport, scoring, persistence, causal read/run routes, and the R.O.S.H./Strategy/replay workspace are implemented. Read-only component health is shown without process controls.
- The React UI supports live-match/map switching, odds/stream readiness, lookup-backed hero selection, causal roster/player defaults, draft version/locking, and dynamic game-state correction. Matches without an explicit provider crosswalk remain blocked rather than falling back to hand-entered or guessed team IDs.
- The causal context, deterministic strategy, bounded OpenDota post-match ingestion, dual-source result persistence, recommendation evaluation, replay API, and replay panel are implemented. An absent exact OpenDota identity remains pending.
- Six sanitized fixed real-match regression cases cover match/map/draft/odds/Vision/strategy boundaries; one runs through dual-source post-match validation. They are regression evidence, not a claim of live cutover.
- `docker-compose.yml` provides an integration-test database only; the API and frontend do not yet have container images.

The remaining completion work is operational: run a full real series, cut over writers, verify rollback, and freeze/tag the legacy repository. These actions are intentionally not simulated by development tests.

## Documentation

- [Database adoption and authority](docs/database.md)
- [Current causal-read boundary](docs/live-context.md)
- [Strategy status and constraints](docs/strategy.md)
- [Operations](docs/operations.md)
- [Deployment, cutover, and rollback](docs/deployment.md)
- [Migration status](docs/migration.md)
