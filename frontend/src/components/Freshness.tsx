import { ClockCountdown } from "@phosphor-icons/react";

const FRESH_LIMIT_SECONDS = 120;

function formatTimestamp(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "时间无效";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(parsed);
}

function ageInSeconds(value: string, now: number): number | null {
  const timestamp = Date.parse(value);
  if (Number.isNaN(timestamp)) return null;
  return Math.max(0, Math.round((now - timestamp) / 1000));
}

export function Freshness({ observedAt, now = Date.now() }: { observedAt: string; now?: number }) {
  const age = ageInSeconds(observedAt, now);
  const isStale = age === null || age > FRESH_LIMIT_SECONDS;
  const ageLabel = age === null ? "时间无效" : age < 60 ? `${age} 秒前` : `${Math.floor(age / 60)} 分钟前`;

  return (
    <span className={isStale ? "freshness freshness-stale" : "freshness"} title={formatTimestamp(observedAt)}>
      <ClockCountdown aria-hidden size={15} weight="bold" />
      <span>{isStale ? `过期 ${ageLabel}` : `新鲜 ${ageLabel}`}</span>
    </span>
  );
}
