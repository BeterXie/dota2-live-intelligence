import { Badge, Button, Spinner } from "@fluentui/react-components";
import { ArrowClockwise, Pulse, Warning } from "@phosphor-icons/react";
import type { HealthState } from "../domain/health";

const STATUS_LABEL = { ok: "正常", degraded: "降级", error: "错误" } as const;
const STATUS_COLOR = { ok: "success", degraded: "warning", error: "danger" } as const;

export function HealthWorkspace({
  state,
  onRefresh,
}: {
  state: HealthState;
  onRefresh: () => void;
}) {
  return (
    <div className="section-page">
      <header className="section-page-title">
        <span><small>PostgreSQL worker heartbeat</small><h1>系统状态</h1></span>
        <Button icon={<ArrowClockwise />} onClick={onRefresh} disabled={state.kind === "loading"}>刷新状态</Button>
      </header>
      {state.kind === "loading" ? <div className="workspace-empty"><Spinner size="small" />正在读取系统状态</div> : null}
      {state.kind === "error" ? <div className="workspace-empty error-copy" role="alert"><Warning aria-hidden size={28} />系统状态暂时无法读取。</div> : null}
      {state.kind === "ready" && state.components.length === 0 ? <div className="workspace-empty">暂无 worker heartbeat。启动独立 worker 后会显示在这里。</div> : null}
      {state.kind === "ready" ? (
        <div className="health-grid" aria-label="组件健康状态">
          {state.components.map((component) => (
            <article className="health-card" key={component.component}>
              <header><Pulse aria-hidden size={23} weight="duotone" /><strong>{component.component}</strong><Badge appearance="tint" color={STATUS_COLOR[component.status]}>{STATUS_LABEL[component.status]}</Badge></header>
              <dl>
                <div><dt>最后心跳</dt><dd>{new Date(component.heartbeatAt).toLocaleString("zh-CN", { hour12: false })}</dd></div>
                <div><dt>错误代码</dt><dd>{component.errorCode || "无"}</dd></div>
              </dl>
            </article>
          ))}
        </div>
      ) : null}
    </div>
  );
}
