import { useEffect, useState } from "react";
import { fetchRosh, runRosh } from "../api/rosh";
import type { RoshState } from "../domain/rosh";

export function useRosh(
  matchId: string | null,
  mapNumber: number | null,
  asOf: string | null,
) {
  const [state, setState] = useState<RoshState>({ kind: "idle" });
  const [running, setRunning] = useState(false);

  useEffect(() => {
    if (matchId === null || mapNumber === null || asOf === null) {
      setState({ kind: "idle" });
      return;
    }
    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchRosh(matchId, mapNumber, asOf, controller.signal)
      .then((analysis) => setState(
        analysis === null ? { kind: "empty" } : { kind: "ready", analysis },
      ))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: "R.O.S.H. 分析暂时无法读取。" });
      });
    return () => controller.abort();
  }, [asOf, mapNumber, matchId]);

  async function run(): Promise<void> {
    if (matchId === null || mapNumber === null) return;
    setRunning(true);
    try {
      const analysis = await runRosh(matchId, mapNumber);
      setState({ kind: "ready", analysis });
    } catch {
      setState({ kind: "error", message: "R.O.S.H. 运行失败，请确认阵容已锁定。" });
    } finally {
      setRunning(false);
    }
  }

  return { state, running, run };
}
