# Migration status

This repository is the new independent `dota2-live-intelligence` project. The legacy `dota2-predictor` repository and its PostgreSQL data remain in place as historical implementation and rollback reference. This project is not a trimmed copy of the legacy runtime.

## Implemented slices

- Python 3.11 project and React/TypeScript/Vite application skeletons;
- PostgreSQL-only `DATABASE_URL` validation and engine/session boundaries;
- schema inventory and fail-closed adoption/runtime preflight;
- isolated `dli_alembic_version` history at `0001_adopt_existing_postgres`;
- narrow repositories for matches, teams, heroes, and odds;
- causal, paginated `GET /api/matches` with complete-odds freshness/readiness;
- minimal operator UI for the live-match list and detail placeholder;
- backend lint/type/unit/PostgreSQL CI, frontend test/build CI, and secret scanning.
- standalone RayBet Match Collector with paginated match-type discovery, strict head-to-head normalization, safe evidence, idempotent causal upsert, `--once`, explicit polling, and bounded request backoff;
- standalone live Odds Collector with per-match isolation, supported complete-group validation, source/receipt times, atomic idempotent writes, `--once`, and explicit live polling.
- process-local RayBet stream resolution with strict URL validation, short TTL caching, per-match backoff, safe append-only availability observations, and no public capability serialization;
- causal match/map detail APIs and a React workspace that switches maps while showing map-specific complete odds and stream readiness.
- phase 3 manual draft save/read/lock APIs with strict ten-slot validation, causal reads, loopback write protection, advisory version allocation, and append-only locking.
- phase 3 manual game-state correction/read APIs with legacy-contract validation, causal manual authority, loopback write protection, derived net-worth lead, and append-only persistence.
- phase 3 operator UI for fixed-position draft entry, duplicate hero/player prevention, version locking, and source-labeled game-state corrections.
- phase 3 append-only Vision V2 observation contract with a tested confidence acceptance boundary, digest-only evidence, and no zero snapshot for unreadable frames.
- phase 3 Vision worker with process-local HLS capture, explicit supported HUD layouts, clock/kill/advantage-bucket recognition, two-frame confirmation, content hashing, and per-match isolation.
- first causal `LiveMatchContextBuilder` with complete fresh odds, locked draft selection, manual-over-accepted-Vision authority, safe stream status, stable blockers, and replayable input references.
- Vision exact-or-bucket economy evidence contract that retains verified legacy advantage buckets as display-only without inventing team totals.
- Phase 4 R.O.S.H. V2 domain/service/repository foundation with signed relative scores, source timing, evidence hashes, locked-draft identity, causal reads, and append-only persistence.
- selective STRATZ R.O.S.H. transport and verified lineup scoring with safe retry/error boundaries, pure fallback unless player coverage is 10/10, and loopback-only read/run APIs.
- Phase 4 deterministic `live-strategy/1.0.0` with four focused rules, causal aggregation, replayable append-only recommendation persistence, loopback read/evaluate APIs, a standalone Strategy worker, and R.O.S.H./Strategy operator panels.
- Phase 5 code deliverables: Postmatch worker, strict RayBet/OpenDota winner reconciliation, append-only strategy evaluations, replay API/panel, safe worker health, a causal comparison script, and deployment/cutover/rollback documentation.
- First-migration review P0: append-only match-state history for causal map/team/status replay; explicit canonical/RayBet/OpenDota/STRATZ team crosswalks; and six sanitized fixed real-match regression cases, including one collection-to-postmatch validation chain.
- First-migration review P0 worker safety reconfirmed through the existing PostgreSQL session advisory lease and same-component concurrency integration test; no duplicate lock implementation was added.
- Directly related P1: pre-match type-3 discovery and complete odds persistence in a separate append-only store, correlated to the live type-1/2 phase by stable RayBet match ID. Strategy documentation now explicitly defines `live-strategy/1.0.0` as observation-only.
- Operator draft migration: the original hero picker, automatic recent-roster defaults, position-aware player correction, and side swap interaction now use the new causal provider crosswalk and persisted PostgreSQL facts. Revision `0011_draft_context_backfill` converts only unambiguous legacy evidence into append-only V2 observations.

The collectors are implemented and verified but do not authorize concurrent legacy/new writers. Cutover remains an operational action outside normal feature development.

## Not implemented

- exact team-total Vision recognition beyond the sanitized regression boundary and accepted-state production for additional HUD layouts;
- legacy cutover or freeze.

No real-money betting endpoint, shadow-order engine, settlement engine, browser extension, offline training platform, event-intelligence platform, email notification system, or governance workflow has been migrated.

## Database compatibility

Normal runtime authority remains the existing PostgreSQL database. The legacy `alembic_version` is required and unchanged. Revision 0001 checks adoption compatibility and records the separate DLI revision; it does not copy the legacy history, delete legacy objects, or rewrite historical rows.

See [database adoption](database.md) for the exact current preflight contract.

## Next direct action

Complete the deployment-side acceptance: one real series, exclusive-writer cutover, rollback rehearsal, and legacy freeze/tag. Development code must not claim these operational actions were performed. Exact team-total Vision recognition remains a fail-closed enhancement.
