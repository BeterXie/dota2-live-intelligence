# LiveMatchContext causal-read boundary

The first immutable `LiveMatchContext` is implemented as an internal application service. It does not call external services and is not yet exposed as a public API. R.O.S.H. readiness is satisfied only by a persisted causal analysis for the selected locked draft version.

The current match-list application service establishes the first causal boundary:

1. `GET /api/matches` accepts an optional timezone-aware `as_of` timestamp; omitting it captures the current UTC time once for the request.
2. Match metadata is selected from the latest append-only `match_state_snapshots_v2` row with `observed_at <= as_of`; map, phase, team names, RayBet team IDs, status, schedule, and BO therefore replay together.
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

The operator draft-context endpoint uses the same boundary. It reads RayBet team IDs from the latest match-state snapshot, resolves them through `team_identity_mappings_v2`, and then selects only completed historical rosters whose match start and fetch time do not exceed `as_of`. Optional legacy role/name facts are also time-bounded. Missing identities return `draft_context.team_identity_missing`; the UI does not expose a manual Provider ID field or guess across namespaces. Player positions from explicit historical assignments retain their confidence/source, while a missing or conflicting assignment is visibly labeled `roster_order`.

The game-state endpoint selects only legacy snapshots captured at or before `as_of`. A manual correction has authority over legacy Vision observations within that causal window, even when a later Vision row exists. Manual corrections append a new source-labeled row with confidence `1.0`; they do not overwrite Vision history.

New Vision observations are classified at a fixed `0.9` confidence boundary. Accepted and display-only observations are both retained for diagnostics, but only accepted exact-total observations enter the context builder. The worker currently recognizes clock, optional kills, and an economy advantage bucket from two compatible non-replay frames; bucket-only evidence is always display-only. Pause remains unavailable rather than being guessed from a repeated clock. Frame evidence is a content SHA-256 only.

`LiveMatchContextBuilder.build(match_id, map_number, as_of)` now:

1. captures or validates one UTC-aware `as_of`;
2. reads the causal match-state snapshot and the selected map's latest complete live odds group at that boundary;
3. resolves each RayBet team ID through the latest causal `team_identity_mappings_v2` row, keeping canonical, RayBet, OpenDota, and STRATZ IDs distinct;
4. selects only the latest complete locked draft at that boundary and requires its canonical teams to match the crosswalk;
5. selects a manual correction when available, otherwise the latest accepted Vision V2 observation; display-only Vision never enters the context;
6. reads safe stream availability without resolving or serializing a capability;
7. applies 120-second odds/stream freshness and 30-second game-state freshness;
8. returns stable snapshot, team-mapping, odds, draft, state, stream, and R.O.S.H. record/time references.

Missing RayBet IDs produce `team.raybet_identity_missing`; missing crosswalk rows produce `team.provider_mapping_missing`; a locked draft whose canonical teams disagree with the crosswalk produces `draft.team_mapping_conflict`. No provider ID is used as another provider's ID merely because the integer values happen to match.

R.O.S.H. contributes `rosh.analysis_missing` until a causal analysis for the selected locked draft version exists. When such an analysis is provided to the builder, its record/time reference is included and the R.O.S.H. readiness becomes ready. Strategy readiness still depends on every other blocker being clear.

The current builder keeps this explicit `as_of` boundary and incorporates only the latest causally valid locked draft, accepted game state, matching R.O.S.H. analysis, and safe stream status. It remains an internal strategy input contract rather than a public aggregate API.
