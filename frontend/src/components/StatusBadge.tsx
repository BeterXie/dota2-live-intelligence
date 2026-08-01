import { Badge } from "@fluentui/react-components";
import type { InputReadiness } from "../domain/matches";

const LABELS: Record<InputReadiness, string> = {
  ready: "就绪",
  stale: "已过期",
  missing: "缺失",
  blocked: "阻塞",
};

type BadgeColor = "success" | "warning" | "danger" | "informative";

const COLORS: Record<InputReadiness, BadgeColor> = {
  ready: "success",
  stale: "warning",
  missing: "danger",
  blocked: "danger",
};

export function StatusBadge({ value }: { value: InputReadiness }) {
  return (
    <Badge appearance="tint" color={COLORS[value]} size="small">
      {LABELS[value]}
    </Badge>
  );
}
