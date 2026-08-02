import { useCallback, useEffect, useState } from "react";
import { fetchComponents } from "../api/health";
import type { HealthState } from "../domain/health";

export function useHealth(enabled: boolean): {
  state: HealthState;
  refresh: () => void;
} {
  const [state, setState] = useState<HealthState>({ kind: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const refresh = useCallback(() => setRequestVersion((value) => value + 1), []);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    void fetchComponents(controller.signal)
      .then((components) => setState({ kind: "ready", components }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error" });
      });
    return () => controller.abort();
  }, [enabled, requestVersion]);
  return { state, refresh };
}
