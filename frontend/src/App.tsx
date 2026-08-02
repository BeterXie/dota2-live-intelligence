import { Button } from "@fluentui/react-components";
import { ArrowClockwise } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { AppHeader, type AppSection } from "./components/AppHeader";
import { HealthWorkspace } from "./components/HealthWorkspace";
import { MatchListEmpty, MatchListError, MatchListLoading } from "./components/MatchCollectionState";
import { MatchDetailShell } from "./components/MatchDetailShell";
import { HealthStrip } from "./components/HealthStrip";
import { MatchList } from "./components/MatchList";
import { PrematchWorkspace } from "./components/PrematchWorkspace";
import { ReplayWorkspace } from "./components/ReplayWorkspace";
import { StrategyHistoryWorkspace } from "./components/StrategyHistoryWorkspace";
import { useLiveMatches } from "./hooks/useLiveMatches";
import { useHealth } from "./hooks/useHealth";
import { useLiveInput } from "./hooks/useLiveInput";
import { useMatchDetail } from "./hooks/useMatchDetail";
import { useRosh } from "./hooks/useRosh";
import { useReplay } from "./hooks/useReplay";
import { useStrategy } from "./hooks/useStrategy";

function formatAsOf(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "同步时间无效";
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(parsed);
}

export default function App() {
  const { state, refresh } = useLiveMatches();
  const health = useHealth(true);
  const [selectedSection, setSelectedSection] = useState<AppSection>("live");
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);
  const [selectedMap, setSelectedMap] = useState<number | null>(null);

  const matches = state.kind === "ready" ? state.page.items : [];

  useEffect(() => {
    if (matches.length === 0) {
      setSelectedMatchId(null);
      return;
    }
    if (!selectedMatchId || !matches.some((match) => match.matchId === selectedMatchId)) {
      setSelectedMatchId(matches[0].matchId);
    }
  }, [matches, selectedMatchId]);

  const selectedMatch = matches.find((match) => match.matchId === selectedMatchId) ?? matches[0];
  const detailState = useMatchDetail(
    selectedMatch?.matchId ?? null,
    selectedMap,
    state.kind === "ready" ? state.page.asOf : null,
  );
  const liveInput = useLiveInput(
    detailState.kind === "ready" ? detailState.detail.match.matchId : null,
    detailState.kind === "ready" ? detailState.detail.selectedMap : null,
    detailState.kind === "ready" ? detailState.detail.asOf : null,
  );
  const strategy = useStrategy(
    detailState.kind === "ready" ? detailState.detail.match.matchId : null,
    detailState.kind === "ready" ? detailState.detail.selectedMap : null,
    detailState.kind === "ready" ? detailState.detail.asOf : null,
  );
  const rosh = useRosh(
    detailState.kind === "ready" ? detailState.detail.match.matchId : null,
    detailState.kind === "ready" ? detailState.detail.selectedMap : null,
    detailState.kind === "ready" ? detailState.detail.asOf : null,
  );
  const replay = useReplay(
    detailState.kind === "ready" ? detailState.detail.match.matchId : null,
    detailState.kind === "ready" ? detailState.detail.selectedMap : null,
  );

  function selectMatch(matchId: string): void {
    setSelectedMatchId(matchId);
    setSelectedMap(null);
  }

  return (
    <div className="app-shell">
      <AppHeader selected={selectedSection} onSelect={setSelectedSection} />
      {selectedSection === "prematch" ? <PrematchWorkspace /> : null}
      {selectedSection === "replay" ? <ReplayWorkspace /> : null}
      {selectedSection === "strategy" ? <StrategyHistoryWorkspace /> : null}
      {selectedSection === "health" ? (
        <HealthWorkspace state={health.state} onRefresh={health.refresh} />
      ) : null}
      {selectedSection === "live" ? <div className="page-frame">
        <aside className="match-rail" aria-labelledby="live-matches-heading">
          <div className="rail-heading">
            <span>
              <small>实时比赛</small>
              <h2 id="live-matches-heading">比赛与地图</h2>
            </span>
            <Button
              appearance="subtle"
              aria-label="刷新实时比赛"
              icon={<ArrowClockwise />}
              onClick={refresh}
              disabled={state.kind === "loading"}
            />
          </div>
          {state.kind === "loading" && <MatchListLoading />}
          {state.kind === "empty" && <MatchListEmpty onRefresh={refresh} />}
          {state.kind === "error" && <MatchListError message={state.message} onRetry={refresh} />}
          {state.kind === "ready" && selectedMatch && (
            <>
              <MatchList
                matches={state.page.items}
                selectedMatchId={selectedMatch.matchId}
                asOf={state.page.asOf}
                onSelect={selectMatch}
              />
              <footer className="rail-footer">
                <span>{state.page.total} 场实时比赛</span>
                <span>同步 {formatAsOf(state.page.asOf)}</span>
              </footer>
            </>
          )}
          <HealthStrip state={health.state} />
        </aside>
        <section className="detail-area" aria-live="polite">
          {detailState.kind === "ready" ? (
            <MatchDetailShell
              detail={detailState.detail}
              liveInput={liveInput}
              strategy={strategy}
              rosh={rosh}
              replay={replay}
              onSelectMap={setSelectedMap}
            />
          ) : detailState.kind === "error" ? (
            <div className="detail-placeholder" role="alert">{detailState.message}</div>
          ) : state.kind === "ready" && selectedMatch ? (
            <div className="detail-placeholder" role="status">正在读取比赛详情</div>
          ) : (
            <div className="detail-placeholder" aria-hidden>
              <span>选择一场实时比赛查看地图上下文</span>
            </div>
          )}
        </section>
      </div> : null}
    </div>
  );
}
