import type { ReplayDetail, ReplayResult } from "../domain/replay";

function record(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error("API_RESPONSE_INVALID:replay");
  }
  return value as Record<string, unknown>;
}
function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error("API_RESPONSE_INVALID:number");
  return value;
}

function side(value: unknown): "radiant" | "dire" {
  if (value !== "radiant" && value !== "dire") throw new Error("API_RESPONSE_INVALID:side");
  return value;
}

function strings(value: unknown): string[] {
  if (!Array.isArray(value) || !value.every((item) => typeof item === "string")) throw new Error("API_RESPONSE_INVALID:strings");
  return value;
}

export function parseReplay(value: unknown): ReplayDetail {
  const root = record(value);
  const result = record(root.result);
  if (!Array.isArray(root.recommendations)) throw new Error("API_RESPONSE_INVALID:recommendations");
  return {
    result: parseReplayResult(result),
    recommendations: root.recommendations.map((raw) => {
      const item = record(raw);
      const evaluation = item.evaluation === null ? null : record(item.evaluation);
      return {
        recommendationId: number(item.recommendation_id),
        action: String(item.action),
        recommendedSide: item.recommended_side === null ? null : side(item.recommended_side),
        confidence: number(item.confidence),
        riskLevel: String(item.risk_level),
        reasons: strings(item.reasons),
        warnings: strings(item.warnings),
        decidedAt: String(item.decided_at),
        evaluation: evaluation === null ? null : {
          evaluationId: number(evaluation.evaluation_id),
          recommendationCorrect: evaluation.recommendation_correct === null ? null : Boolean(evaluation.recommendation_correct),
          evaluatedAt: String(evaluation.evaluated_at),
        },
      };
    }),
  };
}

export function parseReplayResult(value: unknown): ReplayResult {
  const result = record(value);
  return {
    resultId: number(result.result_id),
    matchId: String(result.match_id),
    mapNumber: number(result.map_number),
    dotaMatchId: number(result.dota_match_id),
    winnerSide: side(result.winner_side),
    durationSeconds: result.duration_seconds === null ? null : number(result.duration_seconds),
    radiantKills: result.radiant_kills === null ? null : number(result.radiant_kills),
    direKills: result.dire_kills === null ? null : number(result.dire_kills),
    observedAt: String(result.observed_at),
  };
}

export async function fetchReplays(signal?: AbortSignal): Promise<ReplayResult[]> {
  const response = await fetch("/api/replay?limit=50&offset=0", {
    signal,
    headers: { Accept: "application/json" },
  });
  if (!response.ok) throw new Error(`API_REQUEST_FAILED:${response.status}`);
  const value: unknown = await response.json();
  if (!Array.isArray(value)) throw new Error("API_RESPONSE_INVALID:replay_list");
  return value.map(parseReplayResult);
}

export async function fetchReplay(matchId: string, mapNumber: number, signal?: AbortSignal): Promise<ReplayDetail | null> {
  const response = await fetch(`/api/replay/${encodeURIComponent(matchId)}/maps/${mapNumber}`, { signal, headers: { Accept: "application/json" } });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`API_REQUEST_FAILED:${response.status}`);
  return parseReplay(await response.json());
}
