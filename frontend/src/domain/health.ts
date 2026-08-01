export interface ComponentHealth {
  component: string;
  status: "ok" | "degraded" | "error";
  heartbeatAt: string;
  errorCode: string | null;
}

export type HealthState =
  | { kind: "loading" | "error" }
  | { kind: "ready"; components: ComponentHealth[] };
