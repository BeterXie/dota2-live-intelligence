import { Badge, Button, Field, Input } from "@fluentui/react-components";
import { LockKey, FloppyDisk } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";
import type {
  DraftSide,
  DraftSlot,
  DraftVersion,
  DraftWrite,
  LiveInputMutation,
} from "../domain/liveInput";

const SIDES: DraftSide[] = ["radiant", "dire"];
const POSITIONS = [1, 2, 3, 4, 5];

function blankRows(): Record<DraftSide, string[]> {
  return { radiant: POSITIONS.map(() => ""), dire: POSITIONS.map(() => "") };
}

function positiveInteger(value: string): number | null {
  if (!/^\d+$/.test(value)) return null;
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

function duplicate(values: number[]): boolean {
  return new Set(values).size !== values.length;
}

export function DraftEditor({
  draft,
  mutation,
  onSave,
  onLock,
}: {
  draft: DraftVersion | null;
  mutation: LiveInputMutation;
  onSave: (input: DraftWrite) => Promise<void>;
  onLock: (actor: string) => Promise<void>;
}) {
  const [actor, setActor] = useState("");
  const [canonicalTeamIds, setCanonicalTeamIds] = useState<Record<DraftSide, string>>({
    radiant: "",
    dire: "",
  });
  const [heroIds, setHeroIds] = useState<Record<DraftSide, string[]>>(blankRows);
  const [playerIds, setPlayerIds] = useState<Record<DraftSide, string[]>>(blankRows);

  useEffect(() => {
    if (draft === null) return;
    const nextTeams = { radiant: "", dire: "" };
    const nextHeroes = blankRows();
    const nextPlayers = blankRows();
    for (const slot of draft.slots) {
      const index = slot.position - 1;
      nextTeams[slot.side] = String(slot.canonicalTeamId);
      nextHeroes[slot.side][index] = String(slot.heroId);
      nextPlayers[slot.side][index] = slot.playerId === null ? "" : String(slot.playerId);
    }
    setCanonicalTeamIds(nextTeams);
    setHeroIds(nextHeroes);
    setPlayerIds(nextPlayers);
    setActor(draft.createdBy);
  }, [draft]);

  const validation = useMemo(() => {
    const teams = SIDES.map((side) => positiveInteger(canonicalTeamIds[side]));
    if (teams.some((value) => value === null)) return "请填写两支队伍 ID";
    if (teams[0] === teams[1]) return "天辉与夜魇队伍必须不同";
    const heroes = SIDES.flatMap((side) => heroIds[side].map(positiveInteger));
    if (heroes.some((value) => value === null)) return "请填写 10 个英雄 ID";
    if (duplicate(heroes as number[])) return "英雄不能重复";
    const players = SIDES.flatMap((side) => playerIds[side])
      .filter((value) => value !== "")
      .map(positiveInteger);
    if (players.some((value) => value === null)) return "玩家 ID 必须是正整数";
    if (duplicate(players as number[])) return "玩家不能重复";
    if (actor.trim() === "") return "请填写操作人";
    return null;
  }, [actor, canonicalTeamIds, heroIds, playerIds]);

  const formMatchesDraft = useMemo(() => {
    if (draft === null || validation !== null) return false;
    return draft.slots.every((slot) => {
      const index = slot.position - 1;
      const player = playerIds[slot.side][index];
      return positiveInteger(canonicalTeamIds[slot.side]) === slot.canonicalTeamId
        && positiveInteger(heroIds[slot.side][index]) === slot.heroId
        && (player === "" ? null : positiveInteger(player)) === slot.playerId;
    });
  }, [canonicalTeamIds, draft, heroIds, playerIds, validation]);

  const busy = mutation.kind === "saving";

  function updateRow(
    setter: React.Dispatch<React.SetStateAction<Record<DraftSide, string[]>>>,
    side: DraftSide,
    index: number,
    value: string,
  ): void {
    setter((current) => ({
      ...current,
      [side]: current[side].map((item, row) => row === index ? value : item),
    }));
  }

  async function save(): Promise<void> {
    if (validation !== null) return;
    const slots: DraftSlot[] = SIDES.flatMap((side) => POSITIONS.map((position, index) => ({
      canonicalTeamId: positiveInteger(canonicalTeamIds[side]) as number,
      side,
      position,
      heroId: positiveInteger(heroIds[side][index]) as number,
      playerId: playerIds[side][index] === ""
        ? null
        : positiveInteger(playerIds[side][index]),
    })));
    await onSave({ actor: actor.trim(), slots });
  }

  return (
    <section className="input-card" aria-labelledby="draft-editor-heading">
      <header className="input-card-heading">
        <span>
          <small>最高阵容权威</small>
          <h3 id="draft-editor-heading">人工阵容</h3>
        </span>
        {draft ? (
          <Badge appearance="tint" color={draft.isLocked ? "success" : "warning"}>
            版本 {draft.version} · {draft.isLocked ? "已锁定" : "草稿"}
          </Badge>
        ) : <Badge appearance="outline">尚未保存</Badge>}
      </header>

      <div className="draft-teams">
        {SIDES.map((side) => (
          <div className="draft-team" key={side}>
            <Field label={`${side === "radiant" ? "天辉" : "夜魇"} Canonical 队伍 ID`}>
              <Input
                aria-label={`${side === "radiant" ? "天辉" : "夜魇"} Canonical 队伍 ID`}
                inputMode="numeric"
                value={canonicalTeamIds[side]}
                onChange={(_, data) => setCanonicalTeamIds((current) => ({
                  ...current,
                  [side]: data.value,
                }))}
              />
            </Field>
            <div className="draft-slot-heading" aria-hidden>
              <span>位置</span><span>英雄 ID</span><span>玩家 ID（可空）</span>
            </div>
            {POSITIONS.map((position, index) => (
              <div className="draft-slot" key={position}>
                <strong>{position}</strong>
                <Input
                  aria-label={`${side === "radiant" ? "天辉" : "夜魇"} ${position} 号位英雄 ID`}
                  inputMode="numeric"
                  value={heroIds[side][index]}
                  onChange={(_, data) => updateRow(setHeroIds, side, index, data.value)}
                />
                <Input
                  aria-label={`${side === "radiant" ? "天辉" : "夜魇"} ${position} 号位玩家 ID`}
                  inputMode="numeric"
                  value={playerIds[side][index]}
                  onChange={(_, data) => updateRow(setPlayerIds, side, index, data.value)}
                />
              </div>
            ))}
          </div>
        ))}
      </div>

      <footer className="input-actions">
        <Field label="操作人" validationMessage={validation || undefined}>
          <Input value={actor} onChange={(_, data) => setActor(data.value)} />
        </Field>
        <span>
          <Button
            icon={<FloppyDisk />}
            disabled={validation !== null || busy}
            onClick={() => void save()}
          >保存新版本</Button>
          <Button
            appearance="primary"
            icon={<LockKey />}
            disabled={draft === null || draft.isLocked || !formMatchesDraft || busy}
            onClick={() => void onLock(actor.trim())}
          >锁定阵容</Button>
        </span>
      </footer>
    </section>
  );
}
