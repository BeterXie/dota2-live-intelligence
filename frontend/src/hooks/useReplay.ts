import { useEffect, useState } from "react";
import { fetchReplay } from "../api/replay";
import type { ReplayState } from "../domain/replay";

export function useReplay(matchId: string | null, mapNumber: number | null) {
  const [state, setState] = useState<ReplayState>({ kind: "idle" });
  useEffect(() => {
    if (matchId === null || mapNumber === null) {
      setState({ kind: "idle" });
      return;
    }
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchReplay(matchId, mapNumber, controller.signal)
      .then((detail) => setState(detail ? { kind: "ready", detail } : { kind: "empty" }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: "赛后复盘暂时无法读取。" });
      });
    return () => controller.abort();
  }, [mapNumber, matchId]);
  return state;
}
