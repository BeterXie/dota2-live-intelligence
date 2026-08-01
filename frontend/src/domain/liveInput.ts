export type DraftSide = "radiant" | "dire";

export interface DraftSlot {
  canonicalTeamId: number;
  side: DraftSide;
  position: number;
  heroId: number;
  playerId: number | null;
}

export interface DraftVersion {
  matchId: string;
  mapNumber: number;
  version: number;
  slots: DraftSlot[];
  source: "manual" | "manual_correction";
  isLocked: boolean;
  createdBy: string;
  createdAt: string;
}

export interface DraftCandidatePlayer {
  playerId: number;
  playerName: string | null;
  position: number;
  confidence: number;
  positionSource: string;
}

export interface DraftContextTeam {
  matchSide: "team_one" | "team_two";
  canonicalTeamId: number;
  teamName: string | null;
  rosterMatchId: number | null;
  players: DraftCandidatePlayer[];
}

export interface DraftHero {
  heroId: number;
  localizedName: string | null;
  primaryAttr: "str" | "agi" | "int" | "all" | null;
  imageUrl: string | null;
}

export interface DraftPreparation {
  status: "ready" | "unavailable";
  reason: string;
  source: "provider_identity_crosswalk";
  teams: DraftContextTeam[];
  heroes: DraftHero[];
  asOf: string;
}

export interface GameStateSnapshot {
  snapshotId: number | null;
  matchId: string;
  mapNumber: number;
  gameTimeSeconds: number;
  radiantNetworth: number;
  direNetworth: number;
  networthLead: number;
  radiantKills: number | null;
  direKills: number | null;
  source: "manual_correction" | "vision";
  confidence: number;
  capturedAt: string;
  createdBy: string | null;
}

export interface DraftWrite {
  actor: string;
  slots: DraftSlot[];
}

export interface GameStateCorrection {
  actor: string;
  gameTimeSeconds: number;
  radiantNetworth: number;
  direNetworth: number;
  radiantKills: number | null;
  direKills: number | null;
}

export type LiveInputState =
  | { kind: "idle" }
  | { kind: "loading" }
  | {
    kind: "ready";
    draft: DraftVersion | null;
    context: DraftPreparation;
    gameState: GameStateSnapshot | null;
  }
  | { kind: "error"; message: string };

export type LiveInputMutation =
  | { kind: "idle" }
  | { kind: "saving"; action: "draft" | "lock" | "game_state" }
  | { kind: "error"; message: string };
