import { describe, expect, it } from "vitest";
import { parseReplay, parseReplayResult } from "./replay";

describe("replay parser", () => {
  it("parses confirmed result and recommendation evaluation", () => {
    const value = parseReplay({
      result: {
        result_id: 1,
        match_id: "41",
        map_number: 1,
        dota_match_id: 9001,
        winner_side: "radiant",
        duration_seconds: 2400,
        radiant_kills: 30,
        dire_kills: 20,
        observed_at: "2026-08-01T18:00:00Z",
      },
      recommendations: [{
        recommendation_id: 2,
        action: "observe",
        recommended_side: "radiant",
        confidence: 0.7,
        risk_level: "medium",
        reasons: ["aligned"],
        warnings: [],
        decided_at: "2026-08-01T17:00:00Z",
        evaluation: {
          evaluation_id: 3,
          recommendation_correct: true,
          evaluated_at: "2026-08-01T18:00:00Z",
        },
      }],
    });

    expect(value.result.winnerSide).toBe("radiant");
    expect(value.recommendations[0].evaluation?.recommendationCorrect).toBe(true);
  });

  it("rejects unknown winner sides", () => {
    expect(() => parseReplay({ result: { winner_side: "team_one" }, recommendations: [] })).toThrow();
  });

  it("parses replay list rows with the same result contract", () => {
    const result = parseReplayResult({
      result_id: 1,
      match_id: "41",
      map_number: 2,
      dota_match_id: 9002,
      winner_side: "dire",
      duration_seconds: null,
      radiant_kills: null,
      dire_kills: null,
      observed_at: "2026-08-01T18:00:00Z",
    });

    expect(result.matchId).toBe("41");
    expect(result.mapNumber).toBe(2);
    expect(result.winnerSide).toBe("dire");
  });
});
