import { useCallback, useEffect, useState } from "react";
import { fetchStrategyHistory } from "../api/strategy";
import type { StrategyHistoryState } from "../domain/strategy";

export function useStrategyHistory(): {
  state: StrategyHistoryState;
  refresh: () => void;
} {
  const [state, setState] = useState<StrategyHistoryState>({ kind: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const refresh = useCallback(() => setRequestVersion((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchStrategyHistory(controller.signal)
      .then((recommendations) => setState(
        recommendations.length === 0
          ? { kind: "empty" }
          : { kind: "ready", recommendations },
      ))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: "策略记录暂时无法读取。" });
      });
    return () => controller.abort();
  }, [requestVersion]);

  return { state, refresh };
}
