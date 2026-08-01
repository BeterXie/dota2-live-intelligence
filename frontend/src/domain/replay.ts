export interface ReplayEvaluation {
  evaluationId: number;
  recommendationCorrect: boolean | null;
  evaluatedAt: string;
}

export interface ReplayRecommendation {
  recommendationId: number;
  action: string;
  recommendedSide: "radiant" | "dire" | null;
  confidence: number;
  riskLevel: string;
  reasons: string[];
  warnings: string[];
  decidedAt: string;
  evaluation: ReplayEvaluation | null;
}

export interface ReplayDetail {
  result: {
    resultId: number;
    matchId: string;
    mapNumber: number;
    dotaMatchId: number;
    winnerSide: "radiant" | "dire";
    durationSeconds: number | null;
    radiantKills: number | null;
    direKills: number | null;
    observedAt: string;
  };
  recommendations: ReplayRecommendation[];
}

export type ReplayState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "empty" }
  | { kind: "ready"; detail: ReplayDetail }
  | { kind: "error"; message: string };
