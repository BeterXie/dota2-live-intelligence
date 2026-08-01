import { useEffect, useState } from "react";
import { fetchMatchDetail } from "../api/matches";
import type { MatchDetailState } from "../domain/matches";

const ERROR_MESSAGE = "比赛详情暂时无法读取，请稍后重试。";

export function useMatchDetail(
  matchId: string | null,
  mapNumber: number | null,
  asOf: string | null,
): MatchDetailState {
  const [state, setState] = useState<MatchDetailState>({ kind: "idle" });

  useEffect(() => {
    if (matchId === null || asOf === null) {
      setState({ kind: "idle" });
      return;
    }
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchMatchDetail(matchId, mapNumber, asOf, controller.signal)
      .then((detail) => setState({ kind: "ready", detail }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: ERROR_MESSAGE });
      });
    return () => controller.abort();
  }, [asOf, mapNumber, matchId]);

  return state;
}
