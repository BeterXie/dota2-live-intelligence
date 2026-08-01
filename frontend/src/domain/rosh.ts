export interface RoshAnalysis {
  analysisId: number;
  matchId: string;
  mapNumber: number;
  draftVersion: number;
  relativeAdvantageScore: number | null;
  advantageSide: "radiant" | "dire" | "even" | "unknown";
  confidence: number;
  scoringMode: "pure" | "player_adjusted";
  playerCoverageCount: number;
  factors: string[];
  formulaVersion: string;
  sourceObservedAt: string;
  analyzedAt: string;
}

export type RoshState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "empty" }
  | { kind: "ready"; analysis: RoshAnalysis }
  | { kind: "error"; message: string };
