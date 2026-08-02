import { useCallback, useEffect, useState } from "react";
import { fetchPrematchMatches } from "../api/matches";
import type { MatchesViewState } from "../domain/matches";

const ERROR_MESSAGE = "赛前比赛暂时无法读取，请检查 API 服务后重试。";

export function usePrematchMatches(): {
  state: MatchesViewState;
  refresh: () => void;
} {
  const [state, setState] = useState<MatchesViewState>({ kind: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const refresh = useCallback(() => setRequestVersion((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchPrematchMatches(controller.signal)
      .then((page) => setState(
        page.items.length === 0
          ? { kind: "empty", asOf: page.asOf }
          : { kind: "ready", page },
      ))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: ERROR_MESSAGE });
      });
    return () => controller.abort();
  }, [requestVersion]);

  return { state, refresh };
}
