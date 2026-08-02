import { afterEach, expect, test, vi } from "vitest";
import { fetchLatestStrategy, fetchStrategyHistory, parseStrategy } from "./strategy";

const payload = {
  recommendation_id: 1,
  match_id: "match-1",
  map_number: 1,
  strategy_version: "live-strategy/1.0.0",
  action: "observe",
  recommended_side: "radiant",
  market_type: "winner",
  minimum_price: null,
  observed_price: 1.8,
  model_probability: null,
  market_probability: 0.52,
  edge: null,
  confidence: 0.7,
  risk_level: "medium",
  reasons: ["Signals support radiant without a calibrated value edge."],
  warnings: ["strategy.model_probability_unavailable"],
  context_references: [
    {
      input_type: "odds",
      identifier: "match-1:winner-map-1",
      observed_at: "2026-08-01T17:00:00Z",
    },
  ],
  context_hash: "c".repeat(64),
  decided_at: "2026-08-01T17:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

test("parses the narrow causal recommendation contract", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => payload,
  }));

  const recommendation = await fetchLatestStrategy(
    "match-1", 1, "2026-08-01T17:00:01Z",
  );

  expect(recommendation?.action).toBe("observe");
  expect(recommendation?.modelProbability).toBeNull();
  expect(recommendation?.contextReferences[0].inputType).toBe("odds");
});

test("rejects unknown actions and naive evidence times", () => {
  expect(() => parseStrategy({ ...payload, action: "bet" })).toThrow(
    "API_RESPONSE_INVALID:action",
  );
  expect(() => parseStrategy({
    ...payload,
    context_references: [
      { ...payload.context_references[0], observed_at: "2026-08-01T17:00:00" },
    ],
  })).toThrow("API_RESPONSE_INVALID:observed_at");
});

test("reads the global persisted strategy history", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => [payload],
  });
  vi.stubGlobal("fetch", fetchMock);

  const history = await fetchStrategyHistory();

  expect(history).toHaveLength(1);
  expect(history[0].matchId).toBe("match-1");
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/strategy/history?limit=100&offset=0",
    expect.objectContaining({ signal: undefined }),
  );
});
