export type StrategyAction = "no_action" | "observe" | "consider_bet" | "avoid";
export type StrategyRisk = "low" | "medium" | "high";

export interface StrategyInputReference {
  inputType: string;
  identifier: string;
  observedAt: string;
}

export interface StrategyRecommendation {
  recommendationId: number;
  matchId: string;
  mapNumber: number;
  strategyVersion: string;
  action: StrategyAction;
  recommendedSide: "radiant" | "dire" | null;
  marketType: string | null;
  minimumPrice: number | null;
  observedPrice: number | null;
  modelProbability: number | null;
  marketProbability: number | null;
  edge: number | null;
  confidence: number;
  riskLevel: StrategyRisk;
  reasons: string[];
  warnings: string[];
  contextReferences: StrategyInputReference[];
  contextHash: string;
  decidedAt: string;
}

export type StrategyState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "empty" }
  | { kind: "ready"; recommendation: StrategyRecommendation }
  | { kind: "error"; message: string };

export type StrategyHistoryState =
  | { kind: "loading" | "empty" }
  | { kind: "ready"; recommendations: StrategyRecommendation[] }
  | { kind: "error"; message: string };
