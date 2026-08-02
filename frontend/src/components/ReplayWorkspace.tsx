import { Badge, Button, Spinner } from "@fluentui/react-components";
import { ArrowClockwise, Trophy } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { useReplay } from "../hooks/useReplay";
import { useReplayList } from "../hooks/useReplayList";
import { ReplayPanel } from "./ReplayPanel";

function formatObservedAt(value: string): string {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "时间待确认" : parsed.toLocaleString("zh-CN", { hour12: false });
}

export function ReplayWorkspace() {
  const { state, refresh } = useReplayList();
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const results = state.kind === "ready" ? state.results : [];

  useEffect(() => {
    const keys = results.map((result) => `${result.matchId}:${result.mapNumber}`);
    if (keys.length === 0) setSelectedKey(null);
    else if (!selectedKey || !keys.includes(selectedKey)) setSelectedKey(keys[0]);
  }, [results, selectedKey]);

  const selected = results.find((result) => `${result.matchId}:${result.mapNumber}` === selectedKey);
  const detail = useReplay(selected?.matchId ?? null, selected?.mapNumber ?? null);

  return (
    <div className="section-page">
      <header className="section-page-title">
        <span><small>已确认赛果与建议评估</small><h1>赛后复盘</h1></span>
        <Button icon={<ArrowClockwise />} onClick={refresh} disabled={state.kind === "loading"}>刷新记录</Button>
      </header>
      {state.kind === "loading" ? <div className="workspace-empty"><Spinner size="small" />正在读取复盘记录</div> : null}
      {state.kind === "error" ? <div className="workspace-empty error-copy" role="alert">{state.message}</div> : null}
      {state.kind === "empty" ? (
        <div className="workspace-empty"><Trophy aria-hidden size={40} weight="duotone" /><strong>暂无已确认复盘</strong><p>Postmatch worker 完成双源核对后，赛果和建议评估会显示在这里。</p></div>
      ) : null}
      {state.kind === "ready" && selected ? (
        <div className="records-layout">
          <aside className="record-list" aria-label="复盘记录列表">
            {results.map((result) => {
              const key = `${result.matchId}:${result.mapNumber}`;
              return (
                <Button key={key} appearance="subtle" className="record-list-item" aria-pressed={key === selectedKey} onClick={() => setSelectedKey(key)}>
                  <span><small>比赛 {result.matchId} · 地图 {result.mapNumber}</small><strong>{result.winnerSide === "radiant" ? "天辉胜" : "夜魇胜"}</strong><small>{formatObservedAt(result.observedAt)}</small></span>
                  <Badge appearance="tint">Dota {result.dotaMatchId}</Badge>
                </Button>
              );
            })}
          </aside>
          <main className="record-detail">
            <ReplayPanel state={detail} />
          </main>
        </div>
      ) : null}
    </div>
  );
}
