# Strategy status

No strategy engine, strategy endpoint, recommendation table, or post-match evaluation exists in the current migration slice. The match-list readiness shown by the API and UI is input diagnostics only; it is not a betting recommendation.

R.O.S.H. analysis is now available as a persisted strategy input. It preserves the verified signed relative lineup score, explicit confidence/evidence timing, and pure versus 10/10 player-adjusted mode. It does not convert that score into a probability, stake, recommendation, or order.

Future implementation remains constrained by the repository rules:

- strategies receive a persisted, causal `LiveMatchContext` and do not call external services;
- allowed top-level actions are `no_action`, `observe`, `consider_bet`, and `avoid`;
- missing, stale, conflicting, or future-dated inputs produce blockers or warnings;
- deterministic behavior changes require an explicit strategy version;
- R.O.S.H. is one input and cannot manufacture a probability or stake on its own;
- outputs are explainable recommendations only and never create real or simulated orders.

There is currently no `live-strategy/1.0.0` implementation. Adding a version number before rules, tests, persistence, and replay references exist would falsely imply a released strategy.
