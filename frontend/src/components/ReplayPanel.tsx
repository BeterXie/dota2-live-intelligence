import { Badge, Spinner } from "@fluentui/react-components";
import { Trophy } from "@phosphor-icons/react";
import type { ReplayState } from "../domain/replay";

export function ReplayPanel({ state }: { state: ReplayState }) {
  if (state.kind === "idle" || state.kind === "empty") return null;
  if (state.kind === "loading") {
    return <section className="strategy-panel"><div className="strategy-state"><Spinner size="tiny" />读取赛果</div></section>;
  }
  if (state.kind === "error") {
    return <section className="strategy-panel"><div className="strategy-state strategy-error">{state.message}</div></section>;
  }
  const detail = state.detail;
  return (
    <section className="strategy-panel" aria-labelledby="replay-heading">
      <div className="section-heading">
        <span><small>赛后事实</small><h2 id="replay-heading">赛后复盘</h2></span>
        <Badge appearance="tint">已确认</Badge>
      </div>
      <div className="strategy-content">
        <div className="strategy-conclusion"><Trophy size={22} weight="duotone" /><span><small>OpenDota {detail.result.dotaMatchId}</small><strong>{detail.result.winnerSide === "radiant" ? "天辉胜" : "夜魇胜"}</strong></span></div>
        <div className="strategy-metrics"><span><small>比分</small><strong>{detail.result.radiantKills ?? "待确认"} : {detail.result.direKills ?? "待确认"}</strong></span><span><small>建议数</small><strong>{detail.recommendations.length}</strong></span><span><small>已评估</small><strong>{detail.recommendations.filter((item) => item.evaluation).length}</strong></span></div>
      </div>
    </section>
  );
}
