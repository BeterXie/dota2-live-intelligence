import { Badge, Button } from "@fluentui/react-components";
import { ArrowClockwise, CalendarBlank, LinkSimple, TrendUp } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import type { LiveMatchSummary } from "../domain/matches";
import { usePrematchMatches } from "../hooks/usePrematchMatches";
import { MatchListEmpty, MatchListError, MatchListLoading } from "./MatchCollectionState";
import { MatchList } from "./MatchList";

function formatTime(value: string | null): string {
  if (value === null) return "开赛时间待确认";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "开赛时间待确认";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(parsed);
}

function PrematchDetail({ match }: { match: LiveMatchSummary }) {
  return (
    <div className="section-detail-shell">
      <header className="section-page-header">
        <span>
          <Badge appearance="tint" color="informative">赛前</Badge>
          <small>{match.tournament || "未标注赛事"}</small>
        </span>
        <h1>{match.teamOneName || "队伍一待确认"}<span>vs</span>{match.teamTwoName || "队伍二待确认"}</h1>
        <p><CalendarBlank aria-hidden size={16} />{formatTime(match.scheduledAt)} · {match.bestOf ? `BO${match.bestOf}` : "BO 待确认"}</p>
      </header>
      <div className="prematch-grid">
        <section className="operator-panel">
          <div className="section-heading">
            <span><small>RayBet 赛前市场</small><h2>赛前赔率</h2></span>
            <TrendUp aria-hidden size={22} weight="duotone" />
          </div>
          {match.latestOdds ? (
            <div className="prematch-market">
              <span><small>市场</small><strong>{match.latestOdds.marketType} / {match.latestOdds.period}</strong></span>
              <div className="odds-outcomes">
                {match.latestOdds.outcomes.map((outcome) => (
                  <span key={outcome.outcomeKey}>
                    <small>{outcome.side || outcome.outcomeKey}</small>
                    <strong>{outcome.price.toFixed(2)}</strong>
                  </span>
                ))}
              </div>
              <p>仅展示完整 outcome group，不把赛前价格当作实时策略输入。</p>
            </div>
          ) : (
            <div className="workspace-empty compact-empty">当前没有完整赛前赔率组。</div>
          )}
        </section>
        <section className="operator-panel">
          <div className="section-heading">
            <span><small>因果关联</small><h2>开赛衔接</h2></span>
            <LinkSimple aria-hidden size={22} weight="duotone" />
          </div>
          <div className="prematch-linkage">
            <span><small>RayBet 比赛 ID</small><strong>{match.matchId}</strong></span>
            <span><small>比赛数据</small><strong>{match.readiness.match === "ready" ? "已就绪" : "受阻"}</strong></span>
            <span><small>赔率数据</small><strong>{match.readiness.odds === "ready" ? "已就绪" : match.readiness.odds === "stale" ? "已过期" : "缺失"}</strong></span>
            <p>开赛后继续使用同一比赛 ID 关联 live snapshot，provider team ID 不跨命名空间转换。</p>
            {match.readiness.blockers.length > 0 ? (
              <ul>{match.readiness.blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}</ul>
            ) : null}
          </div>
        </section>
      </div>
      <div className="observation-boundary">
        赛前页是 observation-only：当前没有校准模型概率，不输出下注结论或 stake。
      </div>
    </div>
  );
}

export function PrematchWorkspace() {
  const { state, refresh } = usePrematchMatches();
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);
  const matches = state.kind === "ready" ? state.page.items : [];

  useEffect(() => {
    if (matches.length === 0) {
      setSelectedMatchId(null);
    } else if (!selectedMatchId || !matches.some((match) => match.matchId === selectedMatchId)) {
      setSelectedMatchId(matches[0].matchId);
    }
  }, [matches, selectedMatchId]);

  const selected = matches.find((match) => match.matchId === selectedMatchId) ?? matches[0];
  return (
    <div className="page-frame">
      <aside className="match-rail" aria-labelledby="prematch-heading">
        <div className="rail-heading">
          <span><small>赛前预测</small><h2 id="prematch-heading">待开赛比赛</h2></span>
          <Button appearance="subtle" aria-label="刷新赛前比赛" icon={<ArrowClockwise />} onClick={refresh} disabled={state.kind === "loading"} />
        </div>
        {state.kind === "loading" && <MatchListLoading label="赛前比赛" />}
        {state.kind === "empty" && <MatchListEmpty onRefresh={refresh} phase="prematch" />}
        {state.kind === "error" && <MatchListError message={state.message} onRetry={refresh} />}
        {state.kind === "ready" && selected ? (
          <>
            <MatchList matches={matches} selectedMatchId={selected.matchId} asOf={state.page.asOf} onSelect={setSelectedMatchId} phase="prematch" />
            <footer className="rail-footer"><span>{state.page.total} 场赛前比赛</span><span>正式数据</span></footer>
          </>
        ) : null}
      </aside>
      <section className="detail-area" aria-live="polite">
        {selected ? <PrematchDetail match={selected} /> : <div className="workspace-empty">选择一场赛前比赛查看赔率与开赛关联。</div>}
      </section>
    </div>
  );
}
