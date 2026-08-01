import type {
  DraftSlot,
  DraftVersion,
  DraftWrite,
  GameStateCorrection,
  GameStateSnapshot,
} from "../domain/liveInput";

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

function positiveInteger(value: unknown, field: string): number {
  const parsed = integer(value, field);
  if (parsed <= 0) throw new Error(`API_RESPONSE_INVALID:${field}`);
  return parsed;
}

function nullableInteger(value: unknown, field: string): number | null {
  return value === null ? null : integer(value, field);
}

function dateTime(value: unknown, field: string): string {
  const parsed = string(value, field);
  if (!/(Z|[+-]\d{2}:\d{2})$/i.test(parsed) || Number.isNaN(Date.parse(parsed))) {
    throw new Error(`API_RESPONSE_INVALID:${field}`);
  }
  return parsed;
}

function parseSlot(value: unknown): DraftSlot {
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:draft.slot");
  if (value.side !== "radiant" && value.side !== "dire") {
    throw new Error("API_RESPONSE_INVALID:draft.side");
  }
  return {
    canonicalTeamId: positiveInteger(
      value.canonical_team_id,
      "canonical_team_id",
    ),
    side: value.side,
    position: positiveInteger(value.position, "position"),
    heroId: positiveInteger(value.hero_id, "hero_id"),
    playerId: value.player_id === null
      ? null
      : positiveInteger(value.player_id, "player_id"),
  };
}

function parseDraft(value: unknown): DraftVersion | null {
  if (value === null) return null;
  if (!isRecord(value) || !Array.isArray(value.slots)) {
    throw new Error("API_RESPONSE_INVALID:draft");
  }
  if (value.slots.length !== 10) throw new Error("API_RESPONSE_INVALID:draft.slots");
  if (value.source !== "manual" && value.source !== "manual_correction") {
    throw new Error("API_RESPONSE_INVALID:draft.source");
  }
  if (typeof value.is_locked !== "boolean") {
    throw new Error("API_RESPONSE_INVALID:draft.is_locked");
  }
  return {
    matchId: string(value.match_id, "match_id"),
    mapNumber: integer(value.map_number, "map_number"),
    version: integer(value.version, "version"),
    slots: value.slots.map(parseSlot),
    source: value.source,
    isLocked: value.is_locked,
    createdBy: string(value.created_by, "created_by"),
    createdAt: dateTime(value.created_at, "created_at"),
  };
}

function parseGameState(value: unknown): GameStateSnapshot | null {
  if (value === null) return null;
  if (!isRecord(value)) throw new Error("API_RESPONSE_INVALID:game_state");
  if (value.source !== "manual_correction" && value.source !== "vision") {
    throw new Error("API_RESPONSE_INVALID:game_state.source");
  }
  if (value.created_by !== null && typeof value.created_by !== "string") {
    throw new Error("API_RESPONSE_INVALID:created_by");
  }
  const confidence = number(value.confidence, "confidence");
  const gameTimeSeconds = integer(value.game_time_seconds, "game_time_seconds");
  const radiantNetworth = integer(value.radiant_networth, "radiant_networth");
  const direNetworth = integer(value.dire_networth, "dire_networth");
  if (confidence < 0 || confidence > 1 || gameTimeSeconds < 0
    || radiantNetworth < 0 || direNetworth < 0) {
    throw new Error("API_RESPONSE_INVALID:game_state.range");
  }
  return {
    snapshotId: nullableInteger(value.snapshot_id, "snapshot_id"),
    matchId: string(value.match_id, "match_id"),
    mapNumber: integer(value.map_number, "map_number"),
    gameTimeSeconds,
    radiantNetworth,
    direNetworth,
    networthLead: integer(value.networth_lead, "networth_lead"),
    radiantKills: nullableInteger(value.radiant_kills, "radiant_kills"),
    direKills: nullableInteger(value.dire_kills, "dire_kills"),
    source: value.source,
    confidence,
    capturedAt: dateTime(value.captured_at, "captured_at"),
    createdBy: value.created_by,
  };
}

async function jsonRequest(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!response.ok) throw new Error(`API_REQUEST_FAILED:${response.status}`);
  return response.json();
}

function basePath(matchId: string, mapNumber: number): string {
  return `/api/matches/${encodeURIComponent(matchId)}/maps/${mapNumber}`;
}

export async function fetchLiveInput(
  matchId: string,
  mapNumber: number,
  asOf: string,
  signal?: AbortSignal,
): Promise<{ draft: DraftVersion | null; gameState: GameStateSnapshot | null }> {
  const query = `?as_of=${encodeURIComponent(asOf)}`;
  const base = basePath(matchId, mapNumber);
  const [draft, gameState] = await Promise.all([
    jsonRequest(`${base}/draft${query}`, { signal }),
    jsonRequest(`${base}/game-state${query}`, { signal }),
  ]);
  return { draft: parseDraft(draft), gameState: parseGameState(gameState) };
}

export async function saveDraft(
  matchId: string,
  mapNumber: number,
  input: DraftWrite,
): Promise<DraftVersion> {
  const value = await jsonRequest(`${basePath(matchId, mapNumber)}/draft`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      actor: input.actor,
      slots: input.slots.map((slot) => ({
        canonical_team_id: slot.canonicalTeamId,
        side: slot.side,
        position: slot.position,
        hero_id: slot.heroId,
        player_id: slot.playerId,
      })),
    }),
  });
  const parsed = parseDraft(value);
  if (parsed === null) throw new Error("API_RESPONSE_INVALID:draft");
  return parsed;
}

export async function lockDraft(
  matchId: string,
  mapNumber: number,
  actor: string,
): Promise<DraftVersion> {
  const value = await jsonRequest(`${basePath(matchId, mapNumber)}/draft/lock`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actor }),
  });
  const parsed = parseDraft(value);
  if (parsed === null) throw new Error("API_RESPONSE_INVALID:draft");
  return parsed;
}

export async function correctGameState(
  matchId: string,
  mapNumber: number,
  input: GameStateCorrection,
): Promise<GameStateSnapshot> {
  const value = await jsonRequest(
    `${basePath(matchId, mapNumber)}/game-state/corrections`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: input.actor,
        game_time_seconds: input.gameTimeSeconds,
        radiant_networth: input.radiantNetworth,
        dire_networth: input.direNetworth,
        radiant_kills: input.radiantKills,
        dire_kills: input.direKills,
      }),
    },
  );
  const parsed = parseGameState(value);
  if (parsed === null) throw new Error("API_RESPONSE_INVALID:game_state");
  return parsed;
}
