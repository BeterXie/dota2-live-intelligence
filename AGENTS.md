# AGENTS.md

## Project Scope

This repository contains the new `dota2-live-intelligence` system.

The system is responsible for:

- pre-match and live match collection;
- odds collection and normalization;
- live stream resolution for internal Vision use;
- manual hero, position, and player mapping;
- Vision-based clock, economy, kills, and pause recognition;
- R.O.S.H. lineup analysis;
- explainable betting-strategy recommendations;
- post-match data ingestion and recommendation evaluation;
- the operator-facing React UI.

The system does not provide a real-money betting endpoint.

Do not reintroduce the retired offline feature/training platform, event-intelligence platform, browser extension, shadow-order engine, settlement engine, email-notification system, or milestone/governance workflow unless a request explicitly changes the product scope.

## Architecture Boundaries

Keep the normal data flow:

```text
collectors
→ PostgreSQL
→ LiveMatchContext
→ R.O.S.H./strategy
→ API/UI
→ post-match evaluation
```

Rules:

- PostgreSQL is the runtime authority.
- Collectors persist normalized observations before strategy evaluation.
- Strategy code receives a `LiveMatchContext`; it must not call RayBet, OpenDota, STRATZ, or stream services directly.
- Manual locked draft mappings are authoritative for heroes, positions, and players.
- Vision is authoritative only for accepted dynamic game-state observations.
- API routes do not start, stop, supervise, or restart workers.
- Process supervision belongs to Docker, systemd, or the deployment platform.
- Keep domain logic out of FastAPI routes and React components.
- Avoid catch-all modules comparable to the old `web/app.py`, `live_betting/monitor.py`, `shadow_monitor.py`, or service supervisor.
- Prefer small domain modules with explicit inputs and outputs, but do not split code merely to create more layers.

## Database Rules

The project reuses an existing PostgreSQL database.

- Use `DATABASE_URL` as the only runtime database authority.
- Do not add SQLite runtime support.
- Use a project-specific Alembic version table such as `dli_alembic_version`.
- Never update, delete, or replace the legacy project's `alembic_version`.
- Do not copy the legacy Alembic history into this project.
- The initial migration adopts the existing schema and creates only required V2 objects.
- Do not drop, truncate, rename, or rewrite legacy tables during normal feature work.
- Treat manual draft mappings, live game snapshots, observations, recommendations, and evaluations as append-only unless the schema explicitly defines otherwise.
- Corrections create new records or versions; they do not mutate historical inputs.
- All time-sensitive reads must accept or derive an explicit `as_of` timestamp and must not use future observations.
- Use parameterized SQL or SQLAlchemy expressions. Never interpolate untrusted values into SQL.
- Repository methods should return domain objects or narrow records, not expose arbitrary database connections to API/UI code.
- New indexes must be justified by an actual query path and covered by integration tests where practical.

Before changing a reused table:

1. inspect its current PostgreSQL definition;
2. identify legacy writers and readers;
3. prefer a V2 table or compatibility repository when the old contract is overloaded;
4. add migration and integration coverage;
5. document the compatibility impact.

## Live Data Authority

### Drafts

Authority order:

```text
locked manual draft
> manual correction
> verified exact external draft
> Vision draft hint
> unavailable
```

A strategy-ready draft requires:

- exactly five slots per team;
- unique positions 1 through 5 per team;
- ten unique heroes;
- resolved team and side mapping;
- a locked version;
- explicit handling of missing player IDs.

Do not silently infer missing player identities for strategy use.

### Dynamic Game State

Authority order:

```text
manual correction
> accepted high-confidence Vision snapshot
> display-only low-confidence Vision snapshot
> unavailable
```

Low-confidence observations may be shown for diagnostics but must not silently enter strategy evaluation.

### Odds

- Use complete outcome groups.
- Preserve source observation time.
- Enforce freshness limits.
- Do not treat pre-match transports as live odds.
- Do not manufacture an implied probability when the opposing quote is missing.
- Keep raw-source references separate from normalized market values.

## Strategy Rules

- Strategies output recommendations, not orders.
- Allowed top-level actions should remain narrow: `no_action`, `observe`, `consider_bet`, and `avoid`.
- Every persisted recommendation must include:
  - strategy version;
  - match and map identity;
  - decision time;
  - input/context references;
  - reasons;
  - warnings;
  - confidence and risk;
  - market and price information when applicable.
- Missing, stale, conflicting, or causally invalid inputs must produce blockers or warnings.
- A rule must be deterministic for the same version and context.
- Do not hide thresholds in route handlers, UI components, or environment-specific branches.
- Version strategy behavior when formulas, thresholds, weights, inputs, or aggregation semantics change.
- Logging, refactoring, performance work, and wording changes do not require a strategy-version change unless behavior changes.
- Keep R.O.S.H. analysis as one strategy input. It must not create a probability or stake by itself unless an explicit, tested calibration model is added later.
- Never add automated real-money wagering credentials or endpoints without an explicit product-scope change.

## Vision and Stream Safety

- Signed or short-lived stream URLs are process-local capabilities.
- Do not persist signed stream URLs in PostgreSQL.
- Do not expose them through public API responses.
- Do not include them in logs, exceptions, screenshots, test snapshots, or generated reports.
- Store evidence by safe content reference or digest.
- An unreadable frame must not become a zero-valued game state.
- Record confidence and capture time for every accepted observation.
- HUD-specific recognition changes require focused fixtures or regression tests.

## API Rules

- FastAPI routes validate requests, call application services, and serialize responses.
- Do not place long SQL queries, external HTTP calls, process control, or strategy formulas in route functions.
- Write endpoints must have explicit authorization or local-only protection.
- Error responses must use stable error codes and must not leak secrets or full upstream payloads.
- API response types should be defined narrowly around current UI and integration needs.
- Do not preserve obsolete endpoints solely for compatibility with retired pages.
- Pagination, limits, and time ranges must have safe defaults and upper bounds.

## Frontend Rules

Continue using React, TypeScript, Vite, Fluent UI, Phosphor Icons, and ECharts unless a concrete requirement justifies a change.

Preserve useful visual assets, but rebuild information architecture around:

- live matches;
- pre-match matches;
- draft/live input;
- strategy;
- post-match replay;
- system health.

Guidelines:

- Do not copy the legacy `App.tsx` or giant `MatchWorkspace` as the new application shell.
- Split by user task, not by arbitrary visual fragments.
- Keep data fetching and mutation logic outside presentational components.
- Show source, freshness, readiness, and blockers near affected data.
- The main strategy card should show the actionable conclusion and reasons first; internal IDs and hashes belong in expandable technical details.
- Draft entry must prevent duplicate heroes and duplicate positions before submission.
- Locked draft versions must be visually distinct from drafts.
- Manual corrections and Vision values must be clearly labeled.
- Reuse design tokens and mature components where they still match the new information architecture.
- Add or update focused component tests for changed critical interactions.
- Run TypeScript checking, tests, and production build for frontend changes.

## Code Quality

Python:

- Target Python 3.11 or newer.
- Use type hints on public functions and domain models.
- Prefer immutable dataclasses or validated Pydantic models for domain contracts.
- Keep I/O at infrastructure boundaries.
- Use UTC-aware `datetime` values.
- Reject naive datetimes at domain boundaries.
- Use explicit exceptions with stable error codes for expected failure modes.
- Avoid broad `except Exception` unless isolating one match/job; log a safe error and continue deliberately.
- Do not use global mutable state for match data.
- Keep retry and backoff logic close to external clients or workers.

TypeScript:

- Keep strict type checking enabled.
- Avoid `any`; narrow unknown external data before use.
- Model API states explicitly: loading, ready, stale, blocked, error.
- Do not duplicate backend strategy formulas in the frontend.

General:

- Prefer deletion of retired compatibility code over adding flags that keep two architectures alive.
- Do not create abstractions without at least two concrete uses or a clear boundary need.
- Keep comments focused on why a constraint exists, not on restating code.
- Update directly affected documentation when commands, environment variables, data contracts, or user-visible workflows change.

## Testing and Verification

For normal changes, run focused checks first and then the smallest complete verification set relevant to the change.

Backend examples:

```bash
ruff check <changed paths>
pytest -q <focused tests>
mypy <changed package>
```

Database changes:

```bash
alembic upgrade head
pytest -q tests/integration/postgres/<focused test>
```

Frontend changes:

```bash
npm test -- --run
npm run build
```

Before reporting completion, verify as applicable:

- unit tests;
- PostgreSQL integration tests;
- API contract tests;
- frontend interaction tests;
- linting;
- type checking;
- production build;
- secret scan for changes touching configuration, clients, logs, or stream handling.

Do not claim a check passed unless it was run successfully. State skipped or unavailable checks explicitly.

## No Artificial Workflow or Excessive Task Decomposition

This is a solo-maintained project.

Do not create or simulate:

- Owners, Reviewers, Verifiers, Approvers, or Delivery Managers;
- role-based handoffs or staged ownership transfers;
- SHA freeze tasks or baseline-freezing phases;
- approval gates, sign-offs, or independent verification phases;
- separate process tasks that produce no code, tests, or required documentation.

Testing, linting, type checking, regression checks, and secret scans are technical verification steps, not organizational approval stages.

For normal implementation work, use one continuous workflow:

1. inspect the relevant code;
2. implement the requested change;
3. update directly affected tests or required documentation;
4. run focused verification;
5. report the result and continue.

Do not decompose a normal request into more than 3–5 concrete execution steps.

Each step must directly contribute code, tests, required documentation, or meaningful verification. Do not create separate steps for:

- assigning ownership;
- freezing baselines;
- transferring work between simulated roles;
- approving completed work;
- re-running checks already covered by final verification;
- producing process artifacts.

Merge implementation, directly related documentation, and focused verification whenever practical.

Do not wait for approval after presenting a plan. Continue immediately unless there is an actual technical blocker, high-risk ambiguity, or an operation that explicitly requires confirmation.

## Secrets and Generated Files

Never commit:

- `.env`;
- API tokens;
- cookies;
- authorization headers;
- signed stream URLs;
- raw private upstream payloads;
- local database dumps;
- Vision frames that contain sensitive tokens or URLs;
- generated build output unless the repository explicitly tracks it;
- test logs, screenshots, or reports produced only as local evidence.

Provide sanitized fixtures for tests.

Before adding a new logged field, consider whether it can contain:

- a credential;
- a signed URL;
- personal data;
- a full upstream response;
- an unstable high-volume payload.

## Documentation

Keep these documents current when their corresponding behavior changes:

- `README.md`: setup, normal commands, project scope;
- `docs/database.md`: reused tables, V2 tables, migrations, authority;
- `docs/live-context.md`: context fields, causal reads, readiness;
- `docs/strategy.md`: rules, versions, recommendation meanings;
- `docs/operations.md`: workers, health, deployment, recovery;
- `docs/migration.md`: only while migration is active.

Documentation updates should accompany the implementation that changes the documented behavior. Do not create separate documentation-only process stages unless the documentation itself is the requested deliverable.

## Completion Reports

Report:

- what changed;
- files or modules affected;
- tests and checks actually run;
- known limitations or blockers;
- the next directly useful implementation action when work remains.

Do not report simulated approvals, role handoffs, freeze status, or unrun verification.
