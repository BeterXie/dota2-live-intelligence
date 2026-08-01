import { describe, expect, it } from "vitest";
import { parseComponents } from "./health";

describe("health parser", () => {
  it("parses safe worker status", () => {
    expect(parseComponents([{ component: "strategy", status: "ok", heartbeat_at: "2026-08-01T18:00:00Z", last_success_at: null, last_error_at: null, error_code: null, details: {} }])[0].status).toBe("ok");
  });

  it("rejects unknown statuses", () => {
    expect(() => parseComponents([{ component: "strategy", status: "starting", heartbeat_at: "x", error_code: null }])).toThrow();
  });
});
