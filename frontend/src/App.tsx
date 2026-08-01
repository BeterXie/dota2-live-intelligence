import { Button } from "@fluentui/react-components";
import { ArrowClockwise } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { AppHeader } from "./components/AppHeader";
import { MatchListEmpty, MatchListError, MatchListLoading } from "./components/MatchCollectionState";
import { MatchDetailShell } from "./components/MatchDetailShell";
import { MatchList } from "./components/MatchList";
import { useLiveMatches } from "./hooks/useLiveMatches";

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
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);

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

  return (
    <div className="app-shell">
      <AppHeader />
      <div className="page-frame">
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
                onSelect={setSelectedMatchId}
              />
              <footer className="rail-footer">
                <span>{state.page.total} 场实时比赛</span>
                <span>同步 {formatAsOf(state.page.asOf)}</span>
              </footer>
            </>
          )}
        </aside>
        <section className="detail-area" aria-live="polite">
          {state.kind === "ready" && selectedMatch ? (
            <MatchDetailShell match={selectedMatch} asOf={state.page.asOf} />
          ) : (
            <div className="detail-placeholder" aria-hidden>
              <span>选择一场实时比赛查看地图上下文</span>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
