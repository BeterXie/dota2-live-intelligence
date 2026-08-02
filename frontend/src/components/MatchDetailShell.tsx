import { Badge } from "@fluentui/react-components";
import { Broadcast, Coins, Database, Pulse } from "@phosphor-icons/react";
import type { useLiveInput } from "../hooks/useLiveInput";
import type { useStrategy } from "../hooks/useStrategy";
import type { useRosh } from "../hooks/useRosh";
import type { ReplayState } from "../domain/replay";
import type { MatchDetail } from "../domain/matches";
import { Freshness } from "./Freshness";
import { LiveInputWorkspace } from "./LiveInputWorkspace";
import { ReadinessPanel } from "./ReadinessPanel";
import { ReplayPanel } from "./ReplayPanel";
import { RoshPanel } from "./RoshPanel";
import { StrategyPanel } from "./StrategyPanel";

function formatOdds(value: number): string {
  return value.toFixed(2);
}

function formatGameTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

export function MatchDetailShell({
  detail,
  liveInput,
  strategy,
  rosh,
  replay,
  onSelectMap,
}: {
  detail: MatchDetail;
  liveInput: ReturnType<typeof useLiveInput>;
  strategy: ReturnType<typeof useStrategy>;
  rosh: ReturnType<typeof useRosh>;
  replay: ReplayState;
  onSelectMap: (mapNumber: number) => void;
}) {
  const match = detail.match;
  const asOfTimestamp = Date.parse(detail.asOf);
  const gameState = liveInput.state.kind === "ready" ? liveInput.state.gameState : null;
  return (
    <div className="match-detail-shell">
      <header className="match-detail-header">
        <div>
          <span className="match-kicker">
            <Badge appearance="tint" color="danger">实时</Badge>
            {match.tournament || "未标注赛事"}
          </span>
          <h1>{match.teamOneName || "队伍一待确认"}<span>vs</span>{match.teamTwoName || "队伍二待确认"}</h1>
          <p>
            {match.bestOf ? `BO${match.bestOf}` : "BO 未知"}
            <span aria-hidden> / </span>
            {detail.selectedMap ? `地图 ${detail.selectedMap}` : "地图待确认"}
            <span aria-hidden> / </span>
            比赛 ID {match.matchId}
          </p>
        </div>
        <div className="match-source">
          <span><Database aria-hidden size={16} />来源 PostgreSQL / {match.source}</span>
          <Freshness observedAt={match.updatedAt} now={asOfTimestamp} />
        </div>
      </header>

      <div className="workspace-grid">
        <main className="live-workspace">
          <div className="section-heading">
            <span>
              <small>所选比赛与地图</small>
              <h2>实时比赛工作区</h2>
            </span>
            <span className="map-tabs" aria-label="地图选择">
              {detail.maps.map((mapNumber) => (
                <button
                  className={mapNumber === detail.selectedMap ? "map-chip active" : "map-chip"}
                  key={mapNumber}
                  onClick={() => onSelectMap(mapNumber)}
                  type="button"
                >
                  地图 {mapNumber}
                </button>
              ))}
            </span>
          </div>

          <section className="score-shell" aria-label="比赛状态">
            <div className="team-score">
              <small>天辉</small>
              <strong>{match.teamOneName || "待确认"}</strong>
              <span>{gameState ? `${gameState.radiantKills ?? "待确认"} 击杀 · ${gameState.radiantNetworth.toLocaleString("zh-CN")} 经济` : "状态待录入"}</span>
            </div>
            <div className="live-axis">
              <Pulse aria-hidden size={27} weight="duotone" />
              <strong>{gameState ? formatGameTime(gameState.gameTimeSeconds) : "实时状态待接入"}</strong>
              <small>{gameState ? `${gameState.source === "manual_correction" ? "人工修正" : "Vision"} · 经济差 ${gameState.networthLead > 0 ? "+" : ""}${gameState.networthLead.toLocaleString("zh-CN")}` : "录入时钟、经济与击杀后显示"}</small>
            </div>
            <div className="team-score team-score-away">
              <small>夜魇</small>
              <strong>{match.teamTwoName || "待确认"}</strong>
              <span>{gameState ? `${gameState.direKills ?? "待确认"} 击杀 · ${gameState.direNetworth.toLocaleString("zh-CN")} 经济` : "状态待录入"}</span>
            </div>
          </section>

          <section className="odds-snapshot" aria-labelledby="odds-heading">
            <div>
              <small>当前完整赔率组</small>
              <h3 id="odds-heading">{match.latestOdds ? `${match.latestOdds.marketType} / ${match.latestOdds.period}` : "等待赔率"}</h3>
            </div>
            {match.latestOdds ? (
              <div className="odds-outcomes">
                {match.latestOdds.outcomes.map((outcome) => (
                  <span key={outcome.outcomeKey}>
                    <small>{outcome.side || outcome.outcomeKey}</small>
                    <strong>{formatOdds(outcome.price)}</strong>
                  </span>
                ))}
              </div>
            ) : (
              <span className="missing-signal">未找到 as_of 之前的完整赔率组</span>
            )}
          </section>

          <div className="signal-strip">
            <span><Coins aria-hidden size={18} />赔率来源 RayBet</span>
            {match.latestOdds ? <Freshness observedAt={match.latestOdds.observedAt} now={asOfTimestamp} /> : <span className="missing-signal">无完整赔率组</span>}
            <span>
              <Broadcast aria-hidden size={18} />
              {detail.streamStatus?.available ? "直播流可用" : "直播流未就绪"}
            </span>
            {detail.streamStatus ? (
              <Freshness observedAt={detail.streamStatus.observedAt} now={asOfTimestamp} />
            ) : null}
          </div>

          {detail.selectedMap ? (
            <LiveInputWorkspace
              contextKey={`${match.matchId}:${detail.selectedMap}`}
              state={liveInput.state}
              mutation={liveInput.mutation}
              onSaveDraft={liveInput.saveDraft}
              onLockDraft={liveInput.lockDraft}
              onCorrectGameState={liveInput.correctGameState}
            />
          ) : null}
        </main>
        <aside className="decision-rail">
          <RoshPanel
            rosh={rosh}
            draftLocked={liveInput.state.kind === "ready" && Boolean(liveInput.state.draft?.isLocked)}
          />
          <StrategyPanel strategy={strategy} />
          <ReplayPanel state={replay} />
          <ReadinessPanel readiness={detail.readiness} />
        </aside>
      </div>
    </div>
  );
}
