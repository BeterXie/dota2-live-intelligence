import { useEffect, useState } from "react";
import { evaluateStrategy, fetchLatestStrategy } from "../api/strategy";
import type { StrategyState } from "../domain/strategy";

const LOAD_ERROR = "策略建议暂时无法读取，请稍后重试。";
const EVALUATE_ERROR = "策略评估失败，请检查输入准备状态和本地写入权限。";

export function useStrategy(
  matchId: string | null,
  mapNumber: number | null,
  asOf: string | null,
) {
  const [state, setState] = useState<StrategyState>({ kind: "idle" });
  const [evaluating, setEvaluating] = useState(false);

  useEffect(() => {
    if (matchId === null || mapNumber === null || asOf === null) {
      setState({ kind: "idle" });
      return;
    }
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchLatestStrategy(matchId, mapNumber, asOf, controller.signal)
      .then((recommendation) => setState(
        recommendation === null
          ? { kind: "empty" }
          : { kind: "ready", recommendation },
      ))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: LOAD_ERROR });
      });
    return () => controller.abort();
  }, [asOf, mapNumber, matchId]);

  async function evaluate(): Promise<void> {
    if (matchId === null || mapNumber === null) return;
    setEvaluating(true);
    try {
      const recommendation = await evaluateStrategy(matchId, mapNumber);
      setState({ kind: "ready", recommendation });
    } catch {
      setState({ kind: "error", message: EVALUATE_ERROR });
    } finally {
      setEvaluating(false);
    }
  }

  return { state, evaluating, evaluate };
}
