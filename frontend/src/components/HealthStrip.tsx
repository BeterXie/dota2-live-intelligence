import type { HealthState } from "../domain/health";

export function HealthStrip({ state }: { state: HealthState }) {
  const healthy = state.kind === "ready"
    ? state.components.filter((item) => item.status === "ok").length
    : 0;
  const total = state.kind === "ready" ? state.components.length : 0;
  return (
    <div className="rail-footer" aria-label="系统状态">
      <span>系统状态</span>
      <span>{state.kind === "loading" ? "读取中" : state.kind === "error" ? "不可用" : `${healthy}/${total} 正常`}</span>
    </div>
  );
}
