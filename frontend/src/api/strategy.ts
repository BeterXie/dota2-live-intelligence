import type {
  StrategyAction,
  StrategyInputReference,
  StrategyRecommendation,
  StrategyRisk,
} from "../domain/strategy";

const ACTIONS = new Set<StrategyAction>([
  "no_action",
  "observe",
  "consider_bet",
  "avoid",
]);
const RISKS = new Set<StrategyRisk>(["low", "medium", "high"]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function string(value: unknown, field: string): string {
  if (typeof value !== "string" || value.trim() === "") {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function nullableString(value: unknown, field: string): string | null {
  return value === null ? null : string(value, field);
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

function nullableNumber(value: unknown, field: string): number | null {
  return value === null ? null : number(value, field);
}

function dateTime(value: unknown, field: string): string {
  const parsed = string(value, field);
  if (!/(Z|[+-]\d{2}:\d{2})$/i.test(parsed) || Number.isNaN(Date.parse(parsed))) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return parsed;
}

function strings(value: unknown, field: string): string[] {
  if (!Array.isArray(value) || !value.every((item) => typeof item === "string")) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function inputReference(value: unknown): StrategyInputReference {
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:context_references");
  return {
    inputType: string(value.input_type, "input_type"),
    identifier: string(value.identifier, "identifier"),
    observedAt: dateTime(value.observed_at, "observed_at"),
  };
}

export function parseStrategy(value: unknown): StrategyRecommendation | null {
  if (value === null) return null;
  if (!isRecord(value) || !Array.isArray(value.context_references)) {
    throw new Error("API_RESPONSE_INVALID:strategy");
  }
  if (typeof value.action !== "string" || !ACTIONS.has(value.action as StrategyAction)) {
    throw new Error("API_RESPONSE_INVALID:action");
  }
  if (typeof value.risk_level !== "string" || !RISKS.has(value.risk_level as StrategyRisk)) {
    throw new Error("API_RESPONSE_INVALID:risk_level");
  }
  if (value.recommended_side !== null
    && value.recommended_side !== "radiant"
    && value.recommended_side !== "dire") {
    throw new Error("API_RESPONSE_INVALID:recommended_side");
  }
  const confidence = number(value.confidence, "confidence");
  if (confidence < 0 || confidence > 1) {
    throw new Error("API_RESPONSE_INVALID:confidence");
  }
  return {
    recommendationId: integer(value.recommendation_id, "recommendation_id"),
    matchId: string(value.match_id, "match_id"),
    mapNumber: integer(value.map_number, "map_number"),
    strategyVersion: string(value.strategy_version, "strategy_version"),
    action: value.action as StrategyAction,
    recommendedSide: value.recommended_side,
    marketType: nullableString(value.market_type, "market_type"),
    minimumPrice: nullableNumber(value.minimum_price, "minimum_price"),
    observedPrice: nullableNumber(value.observed_price, "observed_price"),
    modelProbability: nullableNumber(value.model_probability, "model_probability"),
    marketProbability: nullableNumber(value.market_probability, "market_probability"),
    edge: nullableNumber(value.edge, "edge"),
    confidence,
    riskLevel: value.risk_level as StrategyRisk,
    reasons: strings(value.reasons, "reasons"),
    warnings: strings(value.warnings, "warnings"),
    contextReferences: value.context_references.map(inputReference),
    contextHash: string(value.context_hash, "context_hash"),
    decidedAt: dateTime(value.decided_at, "decided_at"),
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

function basePath(matchId: string, mapNumber: number): string {
  return `/api/matches/${encodeURIComponent(matchId)}/maps/${mapNumber}/strategy`;
}

export async function fetchLatestStrategy(
  matchId: string,
  mapNumber: number,
  asOf: string,
  signal?: AbortSignal,
): Promise<StrategyRecommendation | null> {
  const value = await request(
    `${basePath(matchId, mapNumber)}/latest?as_of=${encodeURIComponent(asOf)}`,
    { signal },
  );
  return parseStrategy(value);
}

export async function evaluateStrategy(
  matchId: string,
  mapNumber: number,
): Promise<StrategyRecommendation> {
  const value = await request(`${basePath(matchId, mapNumber)}/evaluate`, {
    method: "POST",
  });
  const recommendation = parseStrategy(value);
  if (recommendation === null) throw new Error("API_RESPONSE_INVALID:strategy");
  return recommendation;
}

export async function fetchStrategyHistory(
  signal?: AbortSignal,
): Promise<StrategyRecommendation[]> {
  const value = await request("/api/strategy/history?limit=100&offset=0", {
    signal,
  });
  if (!Array.isArray(value)) {
    throw new Error("API_RESPONSE_INVALID:strategy_history");
  }
  return value.map((item) => {
    const recommendation = parseStrategy(item);
    if (recommendation === null) {
      throw new Error("API_RESPONSE_INVALID:strategy_history");
    }
    return recommendation;
  });
}
