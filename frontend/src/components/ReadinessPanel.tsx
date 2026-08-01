import { MessageBar, MessageBarBody, MessageBarTitle } from "@fluentui/react-components";
import { ChartLineUp, Pulse, Warning } from "@phosphor-icons/react";
import type { MatchDetailReadiness, MatchReadiness } from "../domain/matches";
import { StatusBadge } from "./StatusBadge";

const BLOCKER_LABELS: Record<string, string> = {
  "match.core_fields_missing": "比赛核心字段不完整",
  "odds.complete_group_missing": "缺少完整赔率组",
  "odds.stale": "最新完整赔率组已过期",
  "stream.status_missing": "尚未检查直播流状态",
  "stream.unavailable": "直播流当前不可用",
  "stream.stale": "直播流状态已过期",
};

function blockerLabel(blocker: string): string {
  return BLOCKER_LABELS[blocker] ?? blocker;
}

export function ReadinessPanel({
  readiness,
}: {
  readiness: MatchReadiness | MatchDetailReadiness;
}) {
  return (
    <section className="readiness-panel" aria-labelledby="readiness-heading">
      <div className="section-heading">
        <span>
          <small>上下文门禁</small>
          <h2 id="readiness-heading">数据准备状态</h2>
        </span>
      </div>
      <dl className="readiness-list">
        <div>
          <dt><Pulse aria-hidden size={18} />比赛数据</dt>
          <dd><StatusBadge value={readiness.match} /></dd>
        </div>
        {"stream" in readiness ? (
          <div>
            <dt><Pulse aria-hidden size={18} />直播流状态</dt>
            <dd><StatusBadge value={readiness.stream} /></dd>
          </div>
        ) : null}
        <div>
          <dt><ChartLineUp aria-hidden size={18} />完整赔率组</dt>
          <dd><StatusBadge value={readiness.odds} /></dd>
        </div>
      </dl>
      {readiness.blockers.length > 0 ? (
        <div className="blocker-list" aria-label="阻塞原因">
          {readiness.blockers.map((blocker) => (
            <MessageBar key={blocker} intent="warning" icon={<Warning size={20} />}>
              <MessageBarBody>
                <MessageBarTitle>尚未就绪</MessageBarTitle>
                {blockerLabel(blocker)}
              </MessageBarBody>
            </MessageBar>
          ))}
        </div>
      ) : (
        <MessageBar intent="success">
          <MessageBarBody>
            <MessageBarTitle>基础输入已就绪</MessageBarTitle>
            当前没有数据阻塞项。
          </MessageBarBody>
        </MessageBar>
      )}
    </section>
  );
}
