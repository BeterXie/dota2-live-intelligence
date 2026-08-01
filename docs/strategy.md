# Strategy

The implemented deterministic version is `live-strategy/1.0.0`. It consumes one immutable, persisted, causal `LiveMatchContext`; neither rules nor aggregation call external services. Recommendations are append-only and replayable from their context references and hash.

This version is intentionally observation-only. `consider_bet` is retained in the persistence contract for a future calibrated strategy version, but `live-strategy/1.0.0` cannot emit it. Pre-match odds are collected for operator context and phase correlation only; they never substitute for a live quote or enter the live strategy context.

## Rules

- `OddsValueRule` validates the complete market group and computes normalized no-vig market probabilities. Without a calibrated model it emits `strategy.model_probability_unavailable` and never manufactures model probability, edge, or minimum price.
- `EconomyTimingRule` emits a bounded radiant/dire/neutral signal from accepted game time and exact net-worth lead.
- `DraftScalingRule` is deliberately neutral until a verified hero timing profile exists; it reports `draft.scaling_profile_unavailable` instead of guessing scaling from hero IDs.
- `RoshDirectionRule` converts the persisted signed R.O.S.H. relative score into a directional signal. It does not turn that score into probability or stake.

## Aggregation

- any readiness blocker produces `no_action` with high risk;
- missing or conflicting canonical-to-RayBet team mapping produces a readiness blocker before price-side selection;
- conflicting non-neutral directions produce `avoid` with high risk;
- an aligned direction produces `observe`, because this version has no calibrated model/value edge;
- no direction produces `no_action` with low risk.

`consider_bet` remains an allowed contract value but this version cannot emit it. A future calibrated model and tested value threshold would require a new strategy version. Missing authoritative team-to-RayBet-outcome mapping also suppresses price selection and adds a warning.

Every persisted recommendation contains strategy version, match/map, decision time, action/side, available market values, confidence/risk, reasons, warnings, causal input references, and a deterministic context hash. The idempotency key is match/map/version/context hash. No recommendation contains credentials, upstream payloads, order, fill, settlement, or stake data.

The standalone Strategy worker evaluates live matches with explicit current maps, isolates per-match failures, and supports `--once`, an explicit interval, and a bounded match limit. Causal latest/history reads are public; manual evaluation is loopback-only.

The Postmatch worker evaluates each recommendation at most once after a confirmed RayBet/OpenDota winner reconciliation. A directional recommendation is marked correct only when its side equals the final radiant/dire winner; recommendations without a side retain `null` correctness. Missing or conflicting final authority produces no evaluation.
