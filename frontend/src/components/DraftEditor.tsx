import { Badge, Button, Field, Input, Select } from "@fluentui/react-components";
import {
  ArrowsLeftRight,
  FloppyDisk,
  LockKey,
  MagnifyingGlass,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { useEffect, useMemo, useRef, useState } from "react";
import type {
  DraftContextTeam,
  DraftHero,
  DraftPreparation,
  DraftSide,
  DraftSlot,
  DraftVersion,
  DraftWrite,
  LiveInputMutation,
} from "../domain/liveInput";

const SIDES: DraftSide[] = ["radiant", "dire"];
const POSITIONS = [1, 2, 3, 4, 5];
const POSITION_LABELS = ["Carry", "Mid", "Offlane", "Soft Support", "Hard Support"];
const ATTRIBUTES = ["str", "agi", "int", "all"] as const;
type Attribute = (typeof ATTRIBUTES)[number];
const ATTRIBUTE_LABELS: Record<Attribute, string> = {
  str: "力量",
  agi: "敏捷",
  int: "智力",
  all: "全才",
};

function blankSlots(): DraftSlot[] {
  return SIDES.flatMap((side) => POSITIONS.map((position) => ({
    canonicalTeamId: 0,
    side,
    position,
    heroId: 0,
    playerId: null,
  })));
}

function contextSlots(context: DraftPreparation): DraftSlot[] {
  if (context.status !== "ready" || context.teams.length !== 2) return blankSlots();
  return context.teams.flatMap((team) => {
    const side = team.matchSide === "team_one" ? "radiant" : "dire";
    return POSITIONS.map((position) => ({
      canonicalTeamId: team.canonicalTeamId,
      side,
      position,
      heroId: 0,
      playerId: team.players.find((player) => player.position === position)?.playerId ?? null,
    }));
  });
}

function duplicate(values: number[]): boolean {
  return new Set(values).size !== values.length;
}

export function DraftEditor({
  context,
  draft,
  mutation,
  onSave,
  onLock,
}: {
  context: DraftPreparation;
  draft: DraftVersion | null;
  mutation: LiveInputMutation;
  onSave: (input: DraftWrite) => Promise<void>;
  onLock: (actor: string) => Promise<void>;
}) {
  const [actor, setActor] = useState(draft?.createdBy ?? "");
  const [slots, setSlots] = useState<DraftSlot[]>(draft?.slots ?? contextSlots(context));
  const [picker, setPicker] = useState<{ side: DraftSide; position: number } | null>(null);
  const [attribute, setAttribute] = useState<Attribute>("str");
  const [heroSearch, setHeroSearch] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setSlots(draft?.slots ?? contextSlots(context));
    if (draft) setActor(draft.createdBy);
  }, [context, draft]);

  useEffect(() => {
    if (!picker) return undefined;
    const timer = window.setTimeout(() => searchRef.current?.focus(), 0);
    return () => window.clearTimeout(timer);
  }, [picker]);

  const validation = useMemo(() => {
    const teamIds = SIDES.map((side) => slots.find((slot) => slot.side === side)?.canonicalTeamId ?? 0);
    if (teamIds.some((teamId) => teamId <= 0)) {
      return context.status === "ready"
        ? "识别到的队伍阵容尚未就绪"
        : "缺少显式 Provider 队伍映射，无法录入阵容";
    }
    if (teamIds[0] === teamIds[1]) return "天辉与夜魇队伍必须不同";
    const heroes = slots.map((slot) => slot.heroId);
    if (heroes.some((heroId) => heroId <= 0)) return "请选择 10 个英雄";
    if (duplicate(heroes)) return "英雄不能重复";
    const players = slots
      .map((slot) => slot.playerId)
      .filter((playerId): playerId is number => playerId !== null);
    if (duplicate(players)) return "选手不能重复";
    if (actor.trim() === "") return "请填写操作人";
    return null;
  }, [actor, context.status, slots]);

  const formMatchesDraft = useMemo(() => {
    if (draft === null || validation !== null || draft.slots.length !== slots.length) return false;
    return draft.slots.every((saved) => slots.some((slot) => (
      slot.canonicalTeamId === saved.canonicalTeamId
      && slot.side === saved.side
      && slot.position === saved.position
      && slot.heroId === saved.heroId
      && slot.playerId === saved.playerId
    )));
  }, [draft, slots, validation]);

  const heroesById = useMemo(
    () => new Map(context.heroes.map((hero) => [hero.heroId, hero])),
    [context.heroes],
  );
  const selectedHeroIds = useMemo(
    () => new Set(slots.filter((slot) => slot.heroId > 0).map((slot) => slot.heroId)),
    [slots],
  );
  const pickerHeroId = picker
    ? slots.find((slot) => slot.side === picker.side && slot.position === picker.position)?.heroId ?? 0
    : 0;
  const pickerHeroes = useMemo(() => {
    const query = heroSearch.trim().toLocaleLowerCase("zh-CN");
    return context.heroes.filter((hero) => (
      (hero.primaryAttr ?? "all") === attribute
      && (!query || (hero.localizedName ?? `英雄 ${hero.heroId}`)
        .toLocaleLowerCase("zh-CN").includes(query))
    ));
  }, [attribute, context.heroes, heroSearch]);
  const busy = mutation.kind === "saving";

  function teamForSide(side: DraftSide): DraftContextTeam | null {
    const teamId = slots.find((slot) => slot.side === side)?.canonicalTeamId;
    return context.teams.find((team) => team.canonicalTeamId === teamId) ?? null;
  }

  function selectHero(hero: DraftHero): void {
    if (!picker) return;
    setSlots((current) => current.map((slot) => (
      slot.side === picker.side && slot.position === picker.position
        ? { ...slot, heroId: hero.heroId }
        : slot
    )));
    setPicker(null);
    setHeroSearch("");
  }

  function clearHero(side: DraftSide, position: number): void {
    setSlots((current) => current.map((slot) => (
      slot.side === side && slot.position === position ? { ...slot, heroId: 0 } : slot
    )));
  }

  function selectPlayer(side: DraftSide, position: number, playerId: number | null): void {
    setSlots((current) => {
      const target = current.find((slot) => slot.side === side && slot.position === position);
      if (!target) return current;
      const previousPlayer = target.playerId;
      return current.map((slot) => {
        if (slot.side !== side) return slot;
        if (slot.position === position) return { ...slot, playerId };
        if (playerId !== null && slot.playerId === playerId) {
          return { ...slot, playerId: previousPlayer };
        }
        return slot;
      });
    });
  }

  function swapSides(): void {
    setSlots((current) => current.map((slot) => ({
      ...slot,
      side: slot.side === "radiant" ? "dire" : "radiant",
    })));
  }

  async function save(): Promise<void> {
    if (validation !== null) return;
    await onSave({
      actor: actor.trim(),
      slots: [...slots].sort((left, right) => (
        Number(left.side === "dire") - Number(right.side === "dire")
        || left.position - right.position
      )),
    });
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

      <div className="draft-context-toolbar">
        <span>
          {context.status === "ready"
            ? "队伍来自显式 Provider Identity Mapping，选手按最近可信阵容与位置预填。"
            : contextReason(context.reason)}
        </span>
        <Button icon={<ArrowsLeftRight />} onClick={swapSides} disabled={context.status !== "ready" && !draft}>
          交换天辉 / 夜魇
        </Button>
      </div>

      <div className="draft-teams">
        {SIDES.map((side) => (
          <DraftTeam
            heroesById={heroesById}
            key={side}
            onClearHero={(position) => clearHero(side, position)}
            onOpenPicker={(position) => setPicker({ side, position })}
            onSelectPlayer={(position, playerId) => selectPlayer(side, position, playerId)}
            side={side}
            slots={slots.filter((slot) => slot.side === side)}
            team={teamForSide(side)}
          />
        ))}
      </div>

      {context.status !== "ready" && !draft ? (
        <div className="draft-context-blocker" role="status">
          <WarningCircle aria-hidden="true" />
          <span>当前比赛无法唯一解析两支 canonical 队伍，已禁止手工填写或混用 Provider ID。</span>
        </div>
      ) : null}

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

      {picker ? (
        <div className="hero-picker-overlay">
          <section aria-label="英雄选择器" aria-modal="true" className="hero-picker-dialog" role="dialog">
            <header className="hero-picker-heading">
              <span>
                <strong>{picker.side === "radiant" ? "天辉" : "夜魇"} {picker.position} 号位</strong>
                <small>{POSITION_LABELS[picker.position - 1]}</small>
              </span>
              <Button
                appearance="subtle"
                aria-label="关闭英雄选择器"
                icon={<X />}
                onClick={() => setPicker(null)}
              />
            </header>
            <div className="hero-picker-controls">
              <div aria-label="英雄属性" role="tablist">
                {ATTRIBUTES.map((key) => (
                  <button
                    aria-selected={attribute === key}
                    className={attribute === key ? "active" : ""}
                    key={key}
                    onClick={() => setAttribute(key)}
                    role="tab"
                    type="button"
                  >{ATTRIBUTE_LABELS[key]}</button>
                ))}
              </div>
              <label>
                <MagnifyingGlass aria-hidden="true" />
                <input
                  aria-label="搜索英雄"
                  onChange={(event) => setHeroSearch(event.target.value)}
                  placeholder="搜索英雄"
                  ref={searchRef}
                  value={heroSearch}
                />
              </label>
            </div>
            <div className="hero-picker-grid">
              {pickerHeroes.map((hero) => {
                const unavailable = selectedHeroIds.has(hero.heroId) && hero.heroId !== pickerHeroId;
                return (
                  <button
                    disabled={unavailable}
                    key={hero.heroId}
                    onClick={() => selectHero(hero)}
                    type="button"
                  >
                    <HeroImage hero={hero} />
                    <span>{hero.localizedName ?? `英雄 ${hero.heroId}`}</span>
                  </button>
                );
              })}
              {pickerHeroes.length === 0 ? <p>没有匹配的英雄</p> : null}
            </div>
          </section>
        </div>
      ) : null}
    </section>
  );
}

function DraftTeam({
  heroesById,
  onClearHero,
  onOpenPicker,
  onSelectPlayer,
  side,
  slots,
  team,
}: {
  heroesById: ReadonlyMap<number, DraftHero>;
  onClearHero: (position: number) => void;
  onOpenPicker: (position: number) => void;
  onSelectPlayer: (position: number, playerId: number | null) => void;
  side: DraftSide;
  slots: DraftSlot[];
  team: DraftContextTeam | null;
}) {
  const label = side === "radiant" ? "天辉" : "夜魇";
  return (
    <section className={`draft-team ${side}`} aria-label={`${label} 阵容`}>
      <header className="draft-team-heading">
        <span>
          <strong>{label} · {team?.teamName ?? "队伍待解析"}</strong>
          <small>
            {team
              ? `Canonical ${team.canonicalTeamId} · ${team.rosterMatchId ? `阵容依据 ${team.rosterMatchId}` : "最近完整阵容缺失"}`
              : "等待显式队伍映射"}
          </small>
        </span>
        <Badge appearance="outline">{slots.filter((slot) => slot.heroId > 0).length}/5</Badge>
      </header>
      <div className="draft-lineup-slots">
        {[...slots].sort((left, right) => left.position - right.position).map((slot) => {
          const hero = heroesById.get(slot.heroId) ?? null;
          const player = team?.players.find((candidate) => candidate.playerId === slot.playerId) ?? null;
          const savedPlayerMissing = slot.playerId !== null
            && !team?.players.some((candidate) => candidate.playerId === slot.playerId);
          return (
            <div className={slot.heroId > 0 ? "draft-lineup-slot filled" : "draft-lineup-slot"} key={slot.position}>
              <button
                aria-label={`选择 ${label} ${slot.position} 号位英雄`}
                className="draft-hero-button"
                onClick={() => onOpenPicker(slot.position)}
                type="button"
              >
                <span className="position-number">{slot.position}</span>
                {hero ? <HeroImage hero={hero} /> : <span className="hero-placeholder" aria-hidden="true" />}
                <span>
                  <strong>{hero?.localizedName ?? (slot.heroId > 0 ? `英雄 ${slot.heroId}` : "选择英雄")}</strong>
                  <small>{POSITION_LABELS[slot.position - 1]}</small>
                </span>
              </button>
              {slot.heroId > 0 ? (
                <Button
                  appearance="subtle"
                  aria-label={`清除 ${label} ${slot.position} 号位英雄`}
                  className="draft-clear-hero"
                  icon={<X />}
                  onClick={() => onClearHero(slot.position)}
                  size="small"
                />
              ) : null}
              <label className="draft-player-select">
                <span>选手</span>
                <Select
                  aria-label={`${label} ${slot.position} 号位选手`}
                  onChange={(_, data) => onSelectPlayer(
                    slot.position,
                    data.value ? Number(data.value) : null,
                  )}
                  value={slot.playerId === null ? "" : String(slot.playerId)}
                >
                  <option value="">未确认</option>
                  {savedPlayerMissing ? <option value={slot.playerId ?? ""}>选手 {slot.playerId}</option> : null}
                  {(team?.players ?? []).map((candidate) => (
                    <option key={candidate.playerId} value={candidate.playerId}>
                      {candidate.playerName ?? `选手 ${candidate.playerId}`}
                      {candidate.position === slot.position ? " · 默认" : ""}
                    </option>
                  ))}
                </Select>
                <small>
                  {player
                    ? `${Math.round(player.confidence * 100)}% · ${positionSource(player.positionSource)}`
                    : team?.players.length ? "可人工改选" : "暂无候选选手"}
                </small>
              </label>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function HeroImage({ hero }: { hero: DraftHero }) {
  return hero.imageUrl ? (
    <img alt="" loading="lazy" src={hero.imageUrl} />
  ) : (
    <span className="hero-image-fallback" aria-hidden="true">
      {(hero.localizedName ?? String(hero.heroId)).slice(0, 1)}
    </span>
  );
}

function positionSource(source: string): string {
  if (source === "roster_order") return "最近阵容顺序";
  if (source === "historical_pattern") return "历史位置模式";
  if (source === "expected_position") return "预期位置";
  return source;
}

function contextReason(reason: string): string {
  const labels: Record<string, string> = {
    "draft_context.match_missing": "比赛状态尚未入库。",
    "draft_context.raybet_team_ids_missing": "上游比赛缺少 RayBet 队伍 ID。",
    "draft_context.team_identity_missing": "RayBet 队伍尚未映射到 canonical 队伍。",
  };
  return labels[reason] ?? "阵容候选暂不可用。";
}
