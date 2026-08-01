export type InputReadiness = "ready" | "stale" | "missing" | "blocked";

export interface OddsOutcome {
  side: string | null;
  outcomeKey: string;
  price: number;
  status: string | null;
}

export interface MatchOddsGroup {
  oddsGroupId: string;
  marketType: string;
  period: string;
  observedAt: string;
  source: "raybet";
  phase: "prematch" | "live";
  freshnessSeconds: number;
  outcomes: OddsOutcome[];
}

export interface MatchReadiness {
  match: "ready" | "blocked";
  odds: "ready" | "stale" | "missing";
  blockers: string[];
}

export interface StreamStatusSummary {
  available: boolean;
  source: "raybet";
  observedAt: string;
  freshnessSeconds: number;
  errorCode: string | null;
}

export interface MatchDetailReadiness extends MatchReadiness {
  stream: InputReadiness;
}

export interface LiveMatchSummary {
  matchId: string;
  tournament: string | null;
  teamOneName: string | null;
  teamTwoName: string | null;
  scheduledAt: string | null;
  bestOf: number | null;
  status: string | null;
  phase: "prematch" | "live";
  updatedAt: string;
  source: "raybet";
  latestOdds: MatchOddsGroup | null;
  readiness: MatchReadiness;
}

export interface LiveMatchesPage {
  items: LiveMatchSummary[];
  total: number;
  limit: number;
  offset: number;
  asOf: string;
}

export interface MatchDetail {
  match: LiveMatchSummary;
  currentMap: number | null;
  selectedMap: number | null;
  maps: number[];
  streamStatus: StreamStatusSummary | null;
  readiness: MatchDetailReadiness;
  asOf: string;
}

export type MatchDetailState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; detail: MatchDetail }
  | { kind: "error"; message: string };

export type MatchesViewState =
  | { kind: "loading" }
  | { kind: "ready"; page: LiveMatchesPage }
  | { kind: "empty"; asOf: string }
  | { kind: "error"; message: string };
