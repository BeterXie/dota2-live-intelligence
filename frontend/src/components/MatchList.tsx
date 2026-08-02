import { Badge, Button } from "@fluentui/react-components";
import { CaretRight, Trophy } from "@phosphor-icons/react";
import type { LiveMatchSummary } from "../domain/matches";
import { Freshness } from "./Freshness";

function leagueLabel(match: LiveMatchSummary): string {
  return match.tournament?.trim() || "未标注赛事";
}

export function MatchList({
  matches,
  selectedMatchId,
  asOf,
  onSelect,
  phase = "live",
}: {
  matches: LiveMatchSummary[];
  selectedMatchId: string;
  asOf: string;
  onSelect: (matchId: string) => void;
  phase?: "live" | "prematch";
}) {
  const asOfTimestamp = Date.parse(asOf);
  return (
    <div className="match-list" aria-label={phase === "live" ? "实时比赛列表" : "赛前比赛列表"}>
      {matches.map((match) => {
        const selected = match.matchId === selectedMatchId;
        return (
          <Button
            key={match.matchId}
            appearance="subtle"
            className="match-list-item"
            aria-pressed={selected}
            onClick={() => onSelect(match.matchId)}
          >
            <span className="match-list-item-main">
              <span className="match-list-meta">
                <span><Trophy aria-hidden size={14} />{leagueLabel(match)}</span>
                <Badge
                  appearance="tint"
                  color={phase === "live" ? "danger" : "informative"}
                  size="small"
                >
                  {phase === "live" ? "进行中" : "赛前"}
                </Badge>
              </span>
              <strong>{match.teamOneName || "队伍一待确认"}<span>vs</span>{match.teamTwoName || "队伍二待确认"}</strong>
              <span className="match-list-foot">
                <span>{match.bestOf ? `BO${match.bestOf}` : "BO 未知"}</span>
                <span>{phase === "live" ? "地图待确认" : "等待开赛"}</span>
                <Freshness observedAt={match.updatedAt} now={asOfTimestamp} />
              </span>
            </span>
            <CaretRight aria-hidden className="match-list-caret" size={17} weight="bold" />
          </Button>
        );
      })}
    </div>
  );
}
