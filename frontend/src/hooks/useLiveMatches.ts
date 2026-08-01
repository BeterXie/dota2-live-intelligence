import { useCallback, useEffect, useRef, useState } from "react";
import { fetchLiveMatches } from "../api/matches";
import type { MatchesViewState } from "../domain/matches";

const ERROR_MESSAGE = "实时比赛暂时无法读取，请检查 API 服务后重试。";

export function useLiveMatches(): {
  state: MatchesViewState;
  refresh: () => void;
} {
  const [state, setState] = useState<MatchesViewState>({ kind: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const activeController = useRef<AbortController | null>(null);

  const refresh = useCallback(() => {
    setRequestVersion((version) => version + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    activeController.current?.abort();
    activeController.current = controller;
    setState({ kind: "loading" });

    void fetchLiveMatches(controller.signal)
      .then((page) => {
        if (page.items.length === 0) {
          setState({ kind: "empty", asOf: page.asOf });
          return;
        }
        setState({ kind: "ready", page });
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: ERROR_MESSAGE });
      });

    return () => controller.abort();
  }, [requestVersion]);

  return { state, refresh };
}
