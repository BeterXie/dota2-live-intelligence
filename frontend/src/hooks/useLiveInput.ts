import { useEffect, useState } from "react";
import {
  correctGameState as postGameStateCorrection,
  fetchLiveInput,
  lockDraft as postDraftLock,
  saveDraft as postDraft,
} from "../api/liveInput";
import type {
  DraftWrite,
  GameStateCorrection,
  LiveInputMutation,
  LiveInputState,
} from "../domain/liveInput";

const LOAD_ERROR = "人工录入数据暂时无法读取，请稍后重试。";
const WRITE_ERROR = "保存失败，请检查输入和 API 的本地写入权限。";

export function useLiveInput(
  matchId: string | null,
  mapNumber: number | null,
  asOf: string | null,
) {
  const [state, setState] = useState<LiveInputState>({ kind: "idle" });
  const [mutation, setMutation] = useState<LiveInputMutation>({ kind: "idle" });

  useEffect(() => {
    if (matchId === null || mapNumber === null || asOf === null) {
      setState({ kind: "idle" });
      return;
    }
    const controller = new AbortController();
    setState({ kind: "loading" });
    setMutation({ kind: "idle" });
    void fetchLiveInput(matchId, mapNumber, asOf, controller.signal)
      .then((value) => setState({ kind: "ready", ...value }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ kind: "error", message: LOAD_ERROR });
      });
    return () => controller.abort();
  }, [asOf, mapNumber, matchId]);

  async function saveDraft(input: DraftWrite): Promise<void> {
    if (matchId === null || mapNumber === null) return;
    setMutation({ kind: "saving", action: "draft" });
    try {
      const draft = await postDraft(matchId, mapNumber, input);
      setState((current) => current.kind === "ready" ? { ...current, draft } : current);
      setMutation({ kind: "idle" });
    } catch {
      setMutation({ kind: "error", message: WRITE_ERROR });
    }
  }

  async function lockDraft(actor: string): Promise<void> {
    if (matchId === null || mapNumber === null) return;
    setMutation({ kind: "saving", action: "lock" });
    try {
      const draft = await postDraftLock(matchId, mapNumber, actor);
      setState((current) => current.kind === "ready" ? { ...current, draft } : current);
      setMutation({ kind: "idle" });
    } catch {
      setMutation({ kind: "error", message: WRITE_ERROR });
    }
  }

  async function correctGameState(input: GameStateCorrection): Promise<void> {
    if (matchId === null || mapNumber === null) return;
    setMutation({ kind: "saving", action: "game_state" });
    try {
      const gameState = await postGameStateCorrection(matchId, mapNumber, input);
      setState((current) => current.kind === "ready" ? { ...current, gameState } : current);
      setMutation({ kind: "idle" });
    } catch {
      setMutation({ kind: "error", message: WRITE_ERROR });
    }
  }

  return { state, mutation, saveDraft, lockDraft, correctGameState };
}
