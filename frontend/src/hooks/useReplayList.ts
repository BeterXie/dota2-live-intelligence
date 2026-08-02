import { useCallback, useEffect, useState } from "react";
import { fetchReplays } from "../api/replay";
import type { ReplayListState } from "../domain/replay";

export function useReplayList(): {
  state: ReplayListState;
  refresh: () => void;
} {
  const [state, setState] = useState<ReplayListState>({ kind: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const refresh = useCallback(() => setRequestVersion((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchReplays(controller.signal)
      .then((results) => setState(
        results.length === 0 ? { kind: "empty" } : { kind: "ready", results },
      ))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: "赛后复盘列表暂时无法读取。" });
      });
    return () => controller.abort();
  }, [requestVersion]);

  return { state, refresh };
}
