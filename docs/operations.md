# Operations

## Current processes

Seven independent developer processes are available in this slice:

- `python -m app.main`: loopback FastAPI service on port 8000;
- `npm run dev` from `frontend`: Vite development UI on port 5173 with `/api` proxied to the API.
- `python -m workers.match_collector`: RayBet pre-match/live discovery, append-only state snapshots, and legacy projection refresh;
- `python -m workers.odds_collector`: phase-aware complete odds collection; pre-match and live groups use separate stores.
- `python -m workers.vision`: process-local HLS capture, HUD recognition, and append-only Vision observations.
- `python -m workers.strategy`: causal context evaluation and append-only deterministic recommendations.
- `python -m workers.postmatch`: dual-source final-result reconciliation and recommendation evaluation.

The stream resolver is an internal instance-level Vision capability, not another service and not an API endpoint. Vision, Strategy, and Postmatch workers support `--once`, explicit polling scope, per-match isolation, and safe error codes. Every worker holds a component-specific PostgreSQL advisory lease, so a duplicate instance fails startup with `worker.already_running` while different components remain independent. Workers update `worker_health_v2`; read-only health endpoints expose that projection. There is no Python supervisor or API process control.

The API also exposes causal R.O.S.H. reads and a loopback-only manual run endpoint. Existing analyses remain readable without `STRATZ_API_TOKEN`; new runs fail with `rosh.stratz_not_configured` until the token is present in the API process environment. STRATZ retries only bounded network, 429, 5xx, and explicitly retryable GraphQL failures. Logs and API errors contain stable categories, never authorization headers or response payloads.

Unreadable frames produce no game-state observation. Recognized frames below confidence `0.9` are persisted as `display_only`; they must not enter strategy context. Evidence is a SHA-256 digest only, never a frame path, raw image, or stream capability.

The current HUD recognizer emits verified economy advantage buckets, not exact team totals, so its observations remain `display_only` regardless of OCR confidence. It may include confirmed clock and kill values. Pause is intentionally unavailable rather than inferred from a repeated clock. Explicit supported layouts are selected with `--layout`; an unknown layout fails startup.

`docker-compose.yml` currently defines only `postgres-integration` under the `integration` profile. It is a disposable PostgreSQL management connection for integration tests, not the existing runtime database and not a production deployment definition. API and frontend container images do not exist in this slice.

## Startup

1. Set `DATABASE_URL` to the existing PostgreSQL database.
2. Run schema inventory.
3. Run `alembic upgrade head` to record the independent DLI adoption revision after preflight succeeds.
4. Run migration readiness verification.
5. Start the API. The API repeats runtime preflight and fails before serving if readiness no longer holds.
6. Start Vite for the current operator UI.
7. After the legacy Match/Odds writer is intentionally stopped, run each collector once and then start each as its own supervised deployment process.
8. Run the Strategy worker once, then start it as a separate supervised deployment process after causal inputs are available.
9. Run the Postmatch worker once, then start it separately after the strategy writer.

The commands are listed in the repository [README](../README.md).

## Fail-closed behavior

Startup is blocked when the database is not PostgreSQL, is read-only, lacks required tables/columns or append-only triggers, is not at the DLI revision, lacks the legacy version table, or has another session actively holding write locks on the reused live tables.

Inventory and readiness scripts emit one JSON document to standard output and return nonzero on failure. Treat that nonzero status as a deployment stop; do not bypass it with an Alembic stamp.

Both collectors support `--once`, explicit intervals, request timeouts, page/match limits, and bounded backoff. Defaults are documented in `.env.template`. The Match Collector fetches match metadata only. The Odds Collector selects causal phase IDs from PostgreSQL, polls live odds at `COLLECTOR_LIVE_INTERVAL_SECONDS`, polls pre-match odds at `COLLECTOR_PREMATCH_INTERVAL_SECONDS`, persists the phases separately, and never triggers strategy.

RayBet match pages can contain multiple games. The Match Collector ignores only rows whose explicit positive `game_id` identifies a non-Dota game and exposes the count as `ignored_non_dota`; missing or malformed game identity remains a normalization error. An odds response with `result: null` means the provider currently has no odds for that match. It is recorded as unavailable/incomplete rather than a transport error, and no group, probability, or fallback price is manufactured.

Use the loopback-only `POST /api/team-identities` endpoint to append an explicit crosswalk before expecting a match to become strategy-ready. Provide canonical, RayBet, OpenDota, and STRATZ IDs when known. A correction is a later row, never an update. Draft entry uses canonical IDs only.

The process-local resolver uses a short TTL and per-match backoff. It validates HTTPS scheme, host allowlist, port, path, userinfo, and fragments before returning a capability to an internal caller. Only the resulting safe availability status is appended to PostgreSQL.

Manual draft save/lock endpoints accept requests only when the direct client address is loopback. They are application writes, not process-control endpoints, and each successful call appends a complete version.

Manual game-state correction endpoints have the same loopback restriction. Each correction appends a normalized `manual_correction` row with confidence `1.0` and no screenshot path; causal reads never request external data and never mutate Vision history.

The Vite operator UI exposes live matches, pre-match observation, post-match replay, global strategy history, and worker health as separate task views. Saving and locking drafts or appending game-state corrections never starts a worker or triggers strategy. Draft entry resolves provider team identity through the explicit crosswalk, preloads the latest complete historical roster and position evidence, and lets the operator choose heroes and correct players without typing provider or canonical IDs. The UI prevents incomplete drafts, duplicate heroes, and duplicate positions before sending a request. Empty replay and strategy history views mean no confirmed result or persisted recommendation exists yet; they are not treated as disabled features.

Strategy reads are causal. Match/map/team/status come from one historical snapshot and canonical draft teams must resolve to the snapshot's RayBet sides through the crosswalk. The manual evaluate endpoint is loopback-only and appends the same deterministic recommendation as the worker for an identical context hash. Blocked inputs are still recorded as `no_action`; directional conflicts become `avoid`; no calibrated model means aligned signals remain `observe` without probability, edge, minimum price, `consider_bet`, or order data. Pre-match odds are never promoted into this context.

## Recovery

- If preflight reports schema incompatibility, stop and inspect its failed check codes. Do not mutate legacy tables speculatively.
- If it reports an active writer, identify and intentionally stop the legacy writer before retrying.
- If the API cannot connect, correct `DATABASE_URL`; do not add SQLite fallback.
- If the UI cannot load matches, confirm the loopback API is running and inspect the API response. The UI does not contain a database URL or direct database access.
- If a collector cycle is degraded, use its safe JSON `error_code`, match ID, and backoff fields. Full exceptions and upstream responses are intentionally absent.
- Process supervision belongs to Docker, systemd, or the deployment platform; do not start or restart collectors through FastAPI.
- If post-match stays pending, confirm an exact OpenDota core match has been ingested and that schedule, team-side names, and all ten locked heroes match. Never relax this to fuzzy identity.
- OpenDota lookup is bounded by `POSTMATCH_OPENDOTA_CANDIDATE_LIMIT`; transport errors are isolated per map and logs never contain API responses or credentials.

See [deployment, cutover, and rollback](deployment.md) for the non-simulated operational completion steps.

Logs, screenshots, test reports, database dumps, signed stream URLs, cookies, tokens, and raw upstream payloads must not be committed. The current configuration contains no upstream credential or real-money wagering setting.
