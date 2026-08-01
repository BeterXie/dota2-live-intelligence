import type { ComponentHealth } from "../domain/health";

export function parseComponents(value: unknown): ComponentHealth[] {
  if (!Array.isArray(value)) throw new Error("API_RESPONSE_INVALID:health");
  return value.map((item) => {
    if (typeof item !== "object" || item === null || Array.isArray(item)) {
      throw new Error("API_RESPONSE_INVALID:health");
    }
    const row = item as Record<string, unknown>;
    if (typeof row.component !== "string"
      || (row.status !== "ok" && row.status !== "degraded" && row.status !== "error")
      || typeof row.heartbeat_at !== "string"
      || (row.error_code !== null && typeof row.error_code !== "string")) {
      throw new Error("API_RESPONSE_INVALID:health");
    }
    return {
      component: row.component,
      status: row.status,
      heartbeatAt: row.heartbeat_at,
      errorCode: row.error_code,
    };
  });
}
export async function fetchComponents(signal?: AbortSignal): Promise<ComponentHealth[]> {
  const response = await fetch("/api/health/components", { signal, headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`API_REQUEST_FAILED:${response.status}`);
  return parseComponents(await response.json());
}
