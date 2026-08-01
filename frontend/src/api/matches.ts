import type {
  InputReadiness,
  LiveMatchesPage,
  LiveMatchSummary,
  MatchOddsGroup,
  MatchReadiness,
  OddsOutcome,
} from "../domain/matches";

const LIVE_MATCHES_URL = "/api/matches?status=live&limit=50";
const READINESS_VALUES = new Set<InputReadiness>([
  "ready",
  "stale",
  "missing",
  "blocked",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requiredString(
  record: Record<string, unknown>,
  field: string,
): string {
  const value = record[field];
  if (typeof value !== "string" || value.trim() === "") {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function optionalString(
  record: Record<string, unknown>,
  field: string,
): string | null {
  const value = record[field];
  if (value === null) return null;
  if (typeof value !== "string") {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function validateDateTime(value: string, field: string): string {
  const hasTimezone = /(Z|[+-]\d{2}:\d{2})$/i.test(value);
  if (!hasTimezone || Number.isNaN(Date.parse(value))) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function requiredDateTime(
  record: Record<string, unknown>,
  field: string,
): string {
  return validateDateTime(requiredString(record, field), field);
}

function optionalDateTime(
  record: Record<string, unknown>,
  field: string,
): string | null {
  const value = optionalString(record, field);
  return value === null ? null : validateDateTime(value, field);
}

function optionalInteger(
  record: Record<string, unknown>,
  field: string,
): number | null {
  const value = record[field];
  if (value === null) return null;
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function requiredInteger(record: Record<string, unknown>, field: string): number {
  const value = requiredNumber(record, field);
  if (!Number.isInteger(value)) throw new Error(`API_RESPONSE_INVALID:${field}`);
  return value;
}

function parseReadinessValue(value: unknown): InputReadiness {
  if (typeof value !== "string" || !READINESS_VALUES.has(value as InputReadiness)) {
    throw new Error("API_RESPONSE_INVALID:readiness");
  }
  return value as InputReadiness;
}

function parseSource(value: unknown): "raybet" {
  if (value !== "raybet") throw new Error("API_RESPONSE_INVALID:source");
  return value;
}

function requiredNumber(record: Record<string, unknown>, field: string): number {
  const value = record[field];
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return value;
}

function parseOutcome(value: unknown): OddsOutcome {
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:outcomes");
  return {
    side: optionalString(value, "side"),
    outcomeKey: requiredString(value, "outcome_key"),
    price: requiredNumber(value, "price"),
    status: optionalString(value, "status"),
  };
}

function parseOdds(value: unknown): MatchOddsGroup | null {
  if (value === null) return null;
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:odds");
  if (!Array.isArray(value.outcomes)) throw new Error("API_RESPONSE_INVALID:outcomes");

  return {
    oddsGroupId: requiredString(value, "odds_group_id"),
    marketType: requiredString(value, "market_type"),
    period: requiredString(value, "period"),
    observedAt: requiredDateTime(value, "observed_at"),
    source: parseSource(value.source),
    freshnessSeconds: requiredInteger(value, "freshness_seconds"),
    outcomes: value.outcomes.map(parseOutcome),
  };
}

function parseReadiness(value: unknown): MatchReadiness {
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:readiness");
  const blockers = value.blockers;
  if (!Array.isArray(blockers) || !blockers.every((item) => typeof item === "string")) {
    throw new Error("API_RESPONSE_INVALID:readiness.blockers");
  }

  if (value.match !== "ready" && value.match !== "blocked") {
    throw new Error("API_RESPONSE_INVALID:readiness.match");
  }
  const odds = parseReadinessValue(value.odds);
  if (odds === "blocked") throw new Error("API_RESPONSE_INVALID:readiness.odds");

  return {
    match: value.match,
    odds,
    blockers,
  };
}

function parseMatch(value: unknown): LiveMatchSummary {
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:items");

  return {
    matchId: requiredString(value, "match_id"),
    tournament: optionalString(value, "tournament"),
    teamOneName: optionalString(value, "team_one"),
    teamTwoName: optionalString(value, "team_two"),
    scheduledAt: optionalDateTime(value, "scheduled_at"),
    bestOf: optionalInteger(value, "best_of"),
    status: optionalString(value, "status"),
    updatedAt: requiredDateTime(value, "updated_at"),
    source: parseSource(value.source),
    latestOdds: parseOdds(value.latest_odds),
    readiness: parseReadiness(value.readiness),
  };
}

function parsePage(value: unknown): LiveMatchesPage {
  if (!isRecord(value) || !Array.isArray(value.items)) {
    throw new Error("API_RESPONSE_INVALID:page");
  }
  if (typeof value.total !== "number" || !Number.isInteger(value.total)) {
    throw new Error("API_RESPONSE_INVALID:total");
  }

  return {
    items: value.items.map(parseMatch),
    total: value.total,
    limit: requiredInteger(value, "limit"),
    offset: requiredInteger(value, "offset"),
    asOf: requiredDateTime(value, "as_of"),
  };
}

export async function fetchLiveMatches(signal?: AbortSignal): Promise<LiveMatchesPage> {
  const response = await fetch(LIVE_MATCHES_URL, {
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw new Error(`API_REQUEST_FAILED:${response.status}`);
  }

  return parsePage(await response.json());
}
