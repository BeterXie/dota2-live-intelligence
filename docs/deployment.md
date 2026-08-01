# Deployment, cutover, and rollback

This repository supplies independent API, Match Collector, Odds Collector, Vision, Strategy, and Postmatch commands. A deployment platform must supervise them as separate processes; FastAPI never controls a worker and there is no Python supervisor. Workers publish safe latest-state heartbeats for the read-only health UI.

## Pre-deployment

1. Set `DATABASE_URL` in the deployment secret store and keep the legacy `alembic_version` value recorded separately.
2. Run schema inventory, `alembic upgrade head`, and migration readiness verification. The required DLI head is `0008_worker_health_v2`.
3. Confirm the legacy Match/Odds/Vision/strategy/postmatch writers are stopped before enabling the corresponding DLI writer. Do not rely on process names alone; preflight must report no conflicting table writer.
4. Run each worker with `--once`. Check only safe structured counts, match IDs, map numbers, observation times, and stable error codes.
5. Compare one selected map at an explicit causal boundary with `python -m scripts.compare_old_new_outputs --match-id <id> --map-number <n> --as-of <UTC>`.

## Start order

Start the API and UI after preflight, then Match and Odds collectors, Vision, Strategy, and Postmatch. Use the commands in the README. Process restart, resource limits, and health probes belong to Docker, systemd, or the deployment platform.

The Postmatch worker confirms a result only when an explicit settled RayBet winner group agrees with one exact OpenDota match. It checks reused core facts first, then performs a bounded team-match lookup and insert-only ingestion. Exact identity requires schedule window, tournament name, team-side names, and all ten draft heroes. Missing identity remains pending; ambiguity or winner disagreement is a conflict and is never auto-corrected.

## Cutover evidence

Deployment completion requires an actual series observed end to end: fresh complete odds, locked draft, accepted/manual live state, R.O.S.H., recommendation, confirmed dual-source result, and evaluation. This repository's tests validate the contracts but do not substitute for that live observation.

The legacy repository remains read-only during this development task. Marking it read-only, stopping its services, and creating a `legacy-final-2026-08` tag are deployment-owner actions and must not be claimed until they are actually performed.

## Rollback

1. Stop DLI writers without deleting their append-only rows.
2. Record the last DLI observation and decision timestamps to detect overlap.
3. Restart only the required legacy processes.
4. Inspect overlapping writes and resolve identity conflicts before another cutover.

Never roll back by deleting V2 rows, changing `dli_alembic_version`, restoring a database snapshot over valid migration-period data, or altering the legacy `alembic_version`.
