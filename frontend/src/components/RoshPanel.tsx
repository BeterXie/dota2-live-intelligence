import { Button, Spinner } from "@fluentui/react-components";
import type { useRosh } from "../hooks/useRosh";

const SIDE = {
  radiant: "天辉",
  dire: "夜魇",
  even: "均势",
  unknown: "未知",
} as const;

export function RoshPanel({
  rosh,
  draftLocked,
}: {
  rosh: ReturnType<typeof useRosh>;
  draftLocked: boolean;
}) {
  const analysis = rosh.state.kind === "ready" ? rosh.state.analysis : null;
  return (
    <section className="rosh-panel" aria-labelledby="rosh-heading">
      <div className="section-heading">
        <span>
          <small>阵容方向输入</small>
          <h2 id="rosh-heading">R.O.S.H.</h2>
        </span>
      </div>
      {rosh.state.kind === "loading" ? (
        <div className="strategy-state"><Spinner size="tiny" />读取分析</div>
      ) : analysis ? (
        <div className="rosh-content">
          <strong>{SIDE[analysis.advantageSide]} · {analysis.relativeAdvantageScore?.toFixed(1) ?? "缺失"}</strong>
          <small>{analysis.scoringMode === "player_adjusted" ? "玩家修正" : "纯阵容"} · 玩家覆盖 {analysis.playerCoverageCount}/10 · 置信度 {Math.round(analysis.confidence * 100)}%</small>
          <ul>{analysis.factors.slice(0, 3).map((factor) => <li key={factor}>{factor}</li>)}</ul>
        </div>
      ) : (
        <div className="strategy-state">
          {rosh.state.kind === "error" ? rosh.state.message : "尚无阵容分析"}
        </div>
      )}
      <div className="strategy-actions">
        <Button
          appearance="secondary"
          disabled={!draftLocked || rosh.running}
          onClick={() => void rosh.run()}
        >
          {rosh.running ? "分析中" : "运行 R.O.S.H."}
        </Button>
        <small>{draftLocked ? "基于当前锁定版本" : "锁定阵容后可运行"}</small>
      </div>
    </section>
  );
}
