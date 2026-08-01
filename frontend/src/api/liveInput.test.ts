import { expect, test, vi } from "vitest";
import { saveDraft } from "./liveInput";

test("parses a complete saved draft response", async () => {
  const slots = [
    ...[1, 2, 3, 4, 5].map((position) => ({
      canonical_team_id: 101,
      side: "radiant",
      position,
      hero_id: position,
      player_id: null,
    })),
    ...[1, 2, 3, 4, 5].map((position) => ({
      canonical_team_id: 202,
      side: "dire",
      position,
      hero_id: position + 5,
      player_id: null,
    })),
  ];
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => ({
      match_id: "rb-1001",
      map_number: 1,
      version: 1,
      slots,
      source: "manual",
      is_locked: false,
      created_by: "operator",
      created_at: "2099-01-02T12:00:10Z",
    }),
  }));

  const saved = await saveDraft("rb-1001", 1, {
    actor: "operator",
    slots: slots.map((slot) => ({
      canonicalTeamId: slot.canonical_team_id,
      side: slot.side as "radiant" | "dire",
      position: slot.position,
      heroId: slot.hero_id,
      playerId: slot.player_id,
    })),
  });

  expect(saved.version).toBe(1);
  expect(saved.slots).toHaveLength(10);
});
