import { Badge, Button, Field, Input } from "@fluentui/react-components";
import { Gauge, FloppyDisk } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";
import type {
  GameStateCorrection,
  GameStateSnapshot,
  LiveInputMutation,
} from "../domain/liveInput";

function nonNegativeInteger(value: string): number | null {
  if (!/^\d+$/.test(value)) return null;
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed >= 0 ? parsed : null;
}

export function GameStateEditor({
  gameState,
  mutation,
  onCorrect,
}: {
  gameState: GameStateSnapshot | null;
  mutation: LiveInputMutation;
  onCorrect: (input: GameStateCorrection) => Promise<void>;
}) {
  const [actor, setActor] = useState("");
  const [clock, setClock] = useState("");
  const [radiantNetworth, setRadiantNetworth] = useState("");
  const [direNetworth, setDireNetworth] = useState("");
  const [radiantKills, setRadiantKills] = useState("");
  const [direKills, setDireKills] = useState("");

  useEffect(() => {
    if (gameState === null) return;
    setClock(String(gameState.gameTimeSeconds));
    setRadiantNetworth(String(gameState.radiantNetworth));
    setDireNetworth(String(gameState.direNetworth));
    setRadiantKills(gameState.radiantKills === null ? "" : String(gameState.radiantKills));
    setDireKills(gameState.direKills === null ? "" : String(gameState.direKills));
    setActor(gameState.createdBy || "");
  }, [gameState]);

  const validation = useMemo(() => {
    if (actor.trim() === "") return "请填写操作人";
    if (nonNegativeInteger(clock) === null) return "游戏时间必须是非负整数秒";
    if (nonNegativeInteger(radiantNetworth) === null || nonNegativeInteger(direNetworth) === null) {
      return "两队经济必须是非负整数";
    }
    if (radiantKills !== "" && nonNegativeInteger(radiantKills) === null) return "天辉击杀数无效";
    if (direKills !== "" && nonNegativeInteger(direKills) === null) return "夜魇击杀数无效";
    return null;
  }, [actor, clock, direKills, direNetworth, radiantKills, radiantNetworth]);

  async function correct(): Promise<void> {
    if (validation !== null) return;
    await onCorrect({
      actor: actor.trim(),
      gameTimeSeconds: nonNegativeInteger(clock) as number,
      radiantNetworth: nonNegativeInteger(radiantNetworth) as number,
      direNetworth: nonNegativeInteger(direNetworth) as number,
      radiantKills: radiantKills === "" ? null : nonNegativeInteger(radiantKills),
      direKills: direKills === "" ? null : nonNegativeInteger(direKills),
    });
  }

  return (
    <section className="input-card" aria-labelledby="game-state-editor-heading">
      <header className="input-card-heading">
        <span>
          <small>追加式动态状态</small>
          <h3 id="game-state-editor-heading">人工游戏状态修正</h3>
        </span>
        {gameState ? (
          <Badge appearance="tint" color={gameState.source === "manual_correction" ? "success" : "informative"}>
            {gameState.source === "manual_correction" ? "人工修正" : "Vision"} · {Math.round(gameState.confidence * 100)}%
          </Badge>
        ) : <Badge appearance="outline">无状态</Badge>}
      </header>
      <div className="state-fields">
        <Field label="游戏时间（秒）"><Input aria-label="游戏时间（秒）" inputMode="numeric" value={clock} onChange={(_, data) => setClock(data.value)} /></Field>
        <Field label="天辉经济"><Input aria-label="天辉经济" inputMode="numeric" value={radiantNetworth} onChange={(_, data) => setRadiantNetworth(data.value)} /></Field>
        <Field label="夜魇经济"><Input aria-label="夜魇经济" inputMode="numeric" value={direNetworth} onChange={(_, data) => setDireNetworth(data.value)} /></Field>
        <Field label="天辉击杀"><Input aria-label="天辉击杀" inputMode="numeric" value={radiantKills} onChange={(_, data) => setRadiantKills(data.value)} /></Field>
        <Field label="夜魇击杀"><Input aria-label="夜魇击杀" inputMode="numeric" value={direKills} onChange={(_, data) => setDireKills(data.value)} /></Field>
        <Field label="操作人" validationMessage={validation || undefined}><Input value={actor} onChange={(_, data) => setActor(data.value)} /></Field>
      </div>
      <footer className="input-actions state-actions">
        <span className="input-note"><Gauge aria-hidden />人工修正优先于 Vision；当前旧表合同暂不保存暂停状态。</span>
        <Button
          icon={<FloppyDisk />}
          disabled={validation !== null || mutation.kind === "saving"}
          onClick={() => void correct()}
        >追加修正</Button>
      </footer>
    </section>
  );
}
