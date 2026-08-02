import { Badge, Button, Spinner } from "@fluentui/react-components";
import { ArrowClockwise, Crosshair } from "@phosphor-icons/react";
import { useStrategyHistory } from "../hooks/useStrategyHistory";

const ACTION_LABEL = {
  no_action: "不操作",
  observe: "继续观察",
  consider_bet: "可考虑",
  avoid: "规避",
} as const;

export function StrategyHistoryWorkspace() {
  const { state, refresh } = useStrategyHistory();
  return (
    <div className="section-page">
      <header className="section-page-title">
        <span><small>持久化、可解释、可回放</small><h1>策略记录</h1></span>
        <Button icon={<ArrowClockwise />} onClick={refresh} disabled={state.kind === "loading"}>刷新记录</Button>
      </header>
      {state.kind === "loading" ? <div className="workspace-empty"><Spinner size="small" />正在读取策略记录</div> : null}
      {state.kind === "error" ? <div className="workspace-empty error-copy" role="alert">{state.message}</div> : null}
      {state.kind === "empty" ? (
        <div className="workspace-empty"><Crosshair aria-hidden size={40} weight="duotone" /><strong>暂无持久化策略记录</strong><p>锁定阵容并运行 Strategy worker 后，no_action、observe 或 avoid 记录会显示在这里。</p></div>
      ) : null}
      {state.kind === "ready" ? (
        <div className="strategy-history" aria-label="策略记录列表">
          {state.recommendations.map((item) => (
            <article className="strategy-record" key={item.recommendationId}>
              <header>
                <span><small>比赛 {item.matchId} · 地图 {item.mapNumber}</small><strong>{item.recommendedSide ? `${item.recommendedSide === "radiant" ? "天辉" : "夜魇"} · ${ACTION_LABEL[item.action]}` : ACTION_LABEL[item.action]}</strong></span>
                <Badge appearance="tint">{item.strategyVersion}</Badge>
              </header>
              <dl>
                <div><dt>置信度</dt><dd>{Math.round(item.confidence * 100)}%</dd></div>
                <div><dt>风险</dt><dd>{item.riskLevel}</dd></div>
                <div><dt>赔率</dt><dd>{item.observedPrice?.toFixed(2) ?? "缺失"}</dd></div>
                <div><dt>决策时间</dt><dd>{new Date(item.decidedAt).toLocaleString("zh-CN", { hour12: false })}</dd></div>
              </dl>
              <ol>{item.reasons.slice(0, 5).map((reason) => <li key={reason}>{reason}</li>)}</ol>
              {item.warnings.length > 0 ? <div className="strategy-warnings">{item.warnings.map((warning) => <span key={warning}>{warning}</span>)}</div> : null}
              <details><summary>技术输入</summary><code>{item.contextHash}</code></details>
            </article>
          ))}
        </div>
      ) : null}
    </div>
  );
}
