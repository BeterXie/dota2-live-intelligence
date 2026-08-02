import { MessageBar, Spinner } from "@fluentui/react-components";
import type {
  DraftWrite,
  GameStateCorrection,
  LiveInputMutation,
  LiveInputState,
} from "../domain/liveInput";
import { DraftEditor } from "./DraftEditor";
import { GameStateEditor } from "./GameStateEditor";

export function LiveInputWorkspace({
  contextKey,
  state,
  mutation,
  onSaveDraft,
  onLockDraft,
  onCorrectGameState,
}: {
  contextKey: string;
  state: LiveInputState;
  mutation: LiveInputMutation;
  onSaveDraft: (input: DraftWrite) => Promise<void>;
  onLockDraft: (actor: string) => Promise<void>;
  onCorrectGameState: (input: GameStateCorrection) => Promise<void>;
}) {
  if (state.kind === "idle" || state.kind === "loading") {
    return <div className="live-input-state" role="status"><Spinner size="tiny" />正在读取人工录入</div>;
  }
  if (state.kind === "error") {
    return <MessageBar intent="error">{state.message}</MessageBar>;
  }
  return (
    <div className="live-input-workspace" key={contextKey}>
      {mutation.kind === "error" ? <MessageBar intent="error">{mutation.message}</MessageBar> : null}
      <DraftEditor
        context={state.context}
        draft={state.draft}
        mutation={mutation}
        onSave={onSaveDraft}
        onLock={onLockDraft}
      />
      <GameStateEditor
        gameState={state.gameState}
        mutation={mutation}
        onCorrect={onCorrectGameState}
      />
    </div>
  );
}
