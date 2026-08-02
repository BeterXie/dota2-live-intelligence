import { Badge, Button, Spinner } from "@fluentui/react-components";
import { Crosshair, Warning } from "@phosphor-icons/react";
import type { useStrategy } from "../hooks/useStrategy";

const ACTION_LABEL = {
  no_action: "不操作",
  observe: "继续观察",
  consider_bet: "可考虑",
  avoid: "规避",
} as const;

const SIDE_LABEL = { radiant: "天辉", dire: "夜魇" } as const;

export function StrategyPanel({
  strategy,
}: {
  strategy: ReturnType<typeof useStrategy>;
}) {
  const recommendation = strategy.state.kind === "ready"
    ? strategy.state.recommendation
    : null;
  return (
    <section className="strategy-panel" aria-labelledby="strategy-heading">
      <div className="section-heading">
        <span>
          <small>解释性建议</small>
          <h2 id="strategy-heading">当前策略</h2>
        </span>
        {recommendation ? (
          <Badge appearance="tint">{ACTION_LABEL[recommendation.action]}</Badge>
        ) : null}
      </div>
      {strategy.state.kind === "loading" ? (
        <div className="strategy-state"><Spinner size="tiny" />读取建议</div>
      ) : strategy.state.kind === "error" ? (
        <div className="strategy-state strategy-error" role="alert">
          <Warning aria-hidden size={18} />{strategy.state.message}
        </div>
      ) : recommendation ? (
        <div className="strategy-content">
          <div className="strategy-conclusion">
            <Crosshair aria-hidden size={22} weight="duotone" />
            <span>
              <small>{recommendation.strategyVersion}</small>
              <strong>
                {recommendation.recommendedSide
                  ? `${SIDE_LABEL[recommendation.recommendedSide]} · ${ACTION_LABEL[recommendation.action]}`
                  : ACTION_LABEL[recommendation.action]}
              </strong>
            </span>
          </div>
          <div className="strategy-metrics">
            <span><small>置信度</small><strong>{Math.round(recommendation.confidence * 100)}%</strong></span>
            <span><small>风险</small><strong>{recommendation.riskLevel}</strong></span>
            <span><small>当前赔率</small><strong>{recommendation.observedPrice?.toFixed(2) ?? "缺失"}</strong></span>
          </div>
          <ol className="strategy-reasons">
            {recommendation.reasons.slice(0, 5).map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ol>
          {recommendation.warnings.length > 0 ? (
            <div className="strategy-warnings" aria-label="策略警告">
              {recommendation.warnings.map((warning) => (
                <span key={warning}>{warning}</span>
              ))}
            </div>
          ) : null}
          <details className="strategy-technical">
            <summary>技术输入</summary>
            <code>{recommendation.contextHash}</code>
            <ul>
              {recommendation.contextReferences.map((reference) => (
                <li key={`${reference.inputType}:${reference.identifier}`}>
                  {reference.inputType} · {reference.identifier}
                </li>
              ))}
            </ul>
          </details>
        </div>
      ) : (
        <div className="strategy-state">尚无持久化建议</div>
      )}
      <div className="strategy-actions">
        <Button
          appearance="primary"
          onClick={() => void strategy.evaluate()}
          disabled={strategy.evaluating}
        >
          {strategy.evaluating ? "评估中" : "运行策略评估"}
        </Button>
        <small>只保存建议，不创建订单</small>
      </div>
    </section>
  );
}
