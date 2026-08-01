# Current causal-read boundary

The full immutable `LiveMatchContext` described by the migration plan is not implemented in this slice. Causal draft and dynamic game-state reads and a Vision V2 acceptance boundary now exist, but there is no R.O.S.H. or strategy context builder yet. Safe stream status is available, while the signed capability stays process-local.

The current match-list application service establishes the first causal boundary:

1. `GET /api/matches` accepts an optional timezone-aware `as_of` timestamp; omitting it captures the current UTC time once for the request.
2. Match rows must have `updated_at <= as_of`.
3. Odds rows must have `received_at <= as_of`.
4. Odds enter the response only as a supported, complete outcome group with at least two distinct outcomes and valid prices.
5. The newest qualifying odds group is selected independently for each returned match.
6. Odds older than 120 seconds at `as_of` remain visible but are marked `stale` and add the `odds.stale` blocker.
7. Missing complete odds add `odds.complete_group_missing`; missing core match fields add `match.core_fields_missing`.
8. Match/map detail reads the selected map's complete odds group and latest stream availability at the same `as_of`.
9. Stream status older than 120 seconds is `stale`; unavailable and missing states add stable blockers without exposing the URL.

Responses include the effective `as_of`, RayBet source labels, odds/stream observation times, computed freshness, and blockers. This makes the list and detail views replayable at a stated boundary without claiming that the full strategy context is ready.

Current exclusions are intentional:

- no request to RayBet or another external service occurs while building the list;
- no incomplete odds group is converted into an implied probability;
- no draft, player, side, current map, or Vision value is guessed; current map is used only when explicitly stored;
- no signed or short-lived stream capability is returned by the API;
- no strategy evaluation is triggered by the API read.

The latest manual draft endpoint is also causal: it selects only complete ten-slot versions created at or before `as_of`. Drafts remain separate from match detail until the phase 3 context builder applies the locked-version authority rule.

The game-state endpoint selects only legacy snapshots captured at or before `as_of`. A manual correction has authority over legacy Vision observations within that causal window, even when a later Vision row exists. Manual corrections append a new source-labeled row with confidence `1.0`; they do not overwrite Vision history.

New Vision observations are classified at a fixed `0.9` confidence boundary. Accepted and display-only observations are both retained for diagnostics, but only accepted observations may enter the future context builder. The V2 contract adds optional pause state and digest-only frame evidence. Capture/recognition wiring and the causal merge with manual corrections are the next slice.

When the full context builder is added, it must keep this explicit `as_of` boundary and incorporate only the latest causally valid locked draft, accepted game state, matching R.O.S.H. analysis, and safe stream status. That later contract is not presented by the current API.
