import type { RoshAnalysis } from "../domain/rosh";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function string(value: unknown, field: string): string {
  if (typeof value !== "string" || value.trim() === "") {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function number(value: unknown, field: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function integer(value: unknown, field: string): number {
  const parsed = number(value, field);
  if (!Number.isInteger(parsed)) throw new Error(`API_RESPONSE_INVALID:${field}`);
  return parsed;
}

function dateTime(value: unknown, field: string): string {
  const parsed = string(value, field);
  if (!/(Z|[+-]\d{2}:\d{2})$/i.test(parsed) || Number.isNaN(Date.parse(parsed))) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return parsed;
}

function parseRosh(value: unknown): RoshAnalysis | null {
  if (value === null) return null;
  if (!isRecord(value) || !Array.isArray(value.factors)
    || !value.factors.every((item) => typeof item === "string")) {
    throw new Error("API_RESPONSE_INVALID:rosh");
  }
  if (!(["radiant", "dire", "even", "unknown"] as unknown[]).includes(
    value.advantage_side,
  )) {
    throw new Error("API_RESPONSE_INVALID:advantage_side");
  }
  if (value.scoring_mode !== "pure" && value.scoring_mode !== "player_adjusted") {
    throw new Error("API_RESPONSE_INVALID:scoring_mode");
  }
  const confidence = number(value.confidence, "confidence");
  return {
    analysisId: integer(value.analysis_id, "analysis_id"),
    matchId: string(value.match_id, "match_id"),
    mapNumber: integer(value.map_number, "map_number"),
    draftVersion: integer(value.draft_version, "draft_version"),
    relativeAdvantageScore: value.relative_advantage_score === null
      ? null
      : number(value.relative_advantage_score, "relative_advantage_score"),
    advantageSide: value.advantage_side as RoshAnalysis["advantageSide"],
    confidence,
    scoringMode: value.scoring_mode,
    playerCoverageCount: integer(value.player_coverage_count, "player_coverage_count"),
    factors: value.factors,
    formulaVersion: string(value.formula_version, "formula_version"),
    sourceObservedAt: dateTime(value.source_observed_at, "source_observed_at"),
    analyzedAt: dateTime(value.analyzed_at, "analyzed_at"),
  };
}

async function request(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!response.ok) throw new Error(`API_REQUEST_FAILED:${response.status}`);
  return response.json();
}

function path(matchId: string, mapNumber: number): string {
  return `/api/matches/${encodeURIComponent(matchId)}/maps/${mapNumber}/rosh`;
}

export async function fetchRosh(
  matchId: string,
  mapNumber: number,
  asOf: string,
  signal?: AbortSignal,
): Promise<RoshAnalysis | null> {
  return parseRosh(await request(
    `${path(matchId, mapNumber)}?as_of=${encodeURIComponent(asOf)}`,
    { signal },
  ));
}

export async function runRosh(
  matchId: string,
  mapNumber: number,
): Promise<RoshAnalysis> {
  const analysis = parseRosh(await request(`${path(matchId, mapNumber)}/run`, {
    method: "POST",
  }));
  if (analysis === null) throw new Error("API_RESPONSE_INVALID:rosh");
  return analysis;
}
