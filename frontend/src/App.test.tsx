import { FluentProvider, webDarkTheme } from "@fluentui/react-components";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import App from "./App";

const page = {
  items: [
    {
      match_id: "rb-1001",
      tournament: "DreamLeague",
      team_one: "Aurora",
      team_two: "Tundra",
      scheduled_at: "2099-01-02T11:00:00Z",
      best_of: 3,
      status: "live",
      phase: "live",
      updated_at: "2099-01-02T12:00:00Z",
      source: "raybet",
      latest_odds: {
        odds_group_id: "group-1",
        market_type: "map_winner",
        period: "map_1",
        observed_at: "2099-01-02T12:00:00Z",
        source: "raybet",
        phase: "live",
        freshness_seconds: 9,
        outcomes: [
          { side: "team_one", outcome_key: "aurora", price: 1.84, status: "open" },
          { side: "team_two", outcome_key: "tundra", price: 2.03, status: "open" },
        ],
      },
      readiness: { match: "ready", odds: "ready", blockers: [] },
    },
    {
      match_id: "rb-1002",
      tournament: null,
      team_one: "Liquid",
      team_two: "Falcons",
      scheduled_at: null,
      best_of: 5,
      status: "live",
      phase: "live",
      updated_at: "2099-01-02T11:55:00Z",
      source: "raybet",
      latest_odds: null,
      readiness: {
        match: "ready",
        odds: "missing",
        blockers: ["odds.complete_group_missing"],
      },
    },
  ],
  total: 2,
  limit: 50,
  offset: 0,
  as_of: "2099-01-02T12:00:09Z",
};

const prematchPage = {
  ...page,
  items: [{
    ...page.items[0],
    match_id: "rb-pre-1",
    status: "scheduled",
    phase: "prematch",
    latest_odds: {
      ...page.items[0].latest_odds,
      phase: "prematch",
    },
  }],
  total: 1,
};

function draftContext() {
  return {
    status: "ready",
    reason: "draft_context.ready",
    source: "provider_identity_crosswalk",
    teams: [
      {
        match_side: "team_one",
        canonical_team_id: 101,
        team_name: "Aurora",
        roster_match_id: 9001,
        players: [1, 2, 3, 4, 5].map((position) => ({
          player_id: 100 + position,
          player_name: `Aurora P${position}`,
          position,
          confidence: 0.9,
          position_source: "historical_pattern",
        })),
      },
      {
        match_side: "team_two",
        canonical_team_id: 202,
        team_name: "Tundra",
        roster_match_id: 9002,
        players: [1, 2, 3, 4, 5].map((position) => ({
          player_id: 200 + position,
          player_name: `Tundra P${position}`,
          position,
          confidence: 0.88,
          position_source: "historical_pattern",
        })),
      },
    ],
    heroes: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((heroId) => ({
      hero_id: heroId,
      localized_name: `英雄 ${heroId}`,
      primary_attr: "str",
      image_url: null,
    })),
    as_of: page.as_of,
  };
}

function detailFor(index: number, selectedMap: number) {
  const match = page.items[index];
  return {
    match: {
      ...match,
      latest_odds: selectedMap === 1 ? match.latest_odds : null,
      readiness: selectedMap === 1
        ? match.readiness
        : {
            match: "ready",
            odds: "missing",
            blockers: ["odds.complete_group_missing"],
          },
    },
    current_map: index === 0 ? 1 : null,
    selected_map: selectedMap,
    maps: index === 0 ? [1, 2, 3] : [1, 2, 3, 4, 5],
    stream_status: index === 0
      ? {
          available: true,
          source: "raybet",
          observed_at: "2099-01-02T12:00:04Z",
          freshness_seconds: 5,
          error_code: null,
        }
      : null,
    readiness: {
      match: "ready",
      odds: selectedMap === 1 && match.latest_odds ? "ready" : "missing",
      stream: index === 0 ? "ready" : "missing",
      blockers: index === 0 && selectedMap === 1
        ? []
        : ["odds.complete_group_missing", "stream.status_missing"],
    },
    as_of: page.as_of,
  };
}

function response(body: unknown, ok = true): Response {
  return {
    ok,
    status: ok ? 200 : 503,
    json: async () => body,
  } as Response;
}

function renderApp() {
  return render(
    <FluentProvider theme={webDarkTheme}>
      <App />
    </FluentProvider>,
  );
}

test("shows loading before the API resolves", () => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
  renderApp();
  expect(screen.getByRole("status", { name: "正在读取实时比赛" })).toBeInTheDocument();
});

test("renders ready data and switches the selected match shell", async () => {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith("/api/matches?")) return Promise.resolve(response(page));
    if (url.includes("/rosh?")) return Promise.resolve(response(null));
    if (url.includes("/strategy/latest")) return Promise.resolve(response(null));
    if (url.includes("/draft/context?")) return Promise.resolve(response(draftContext()));
    if (url.includes("/draft?") || url.includes("/game-state?")) {
      return Promise.resolve(response(null));
    }
    if (url.includes("rb-1002")) return Promise.resolve(response(detailFor(1, 1)));
    if (url.includes("/maps/2")) return Promise.resolve(response(detailFor(0, 2)));
    return Promise.resolve(response(detailFor(0, 1)));
  });
  vi.stubGlobal("fetch", fetchMock);
  renderApp();

  expect(await screen.findByRole("heading", { name: "Aurora vs Tundra" })).toBeInTheDocument();
  expect(screen.getByText("来源 PostgreSQL / raybet")).toBeInTheDocument();
  expect(screen.getByText("map_winner / map_1")).toBeInTheDocument();
  expect(screen.getByText("直播流可用")).toBeInTheDocument();
  expect(screen.getAllByText("就绪").length).toBeGreaterThanOrEqual(2);

  fireEvent.click(screen.getByRole("button", { name: "地图 2" }));
  expect(await screen.findByText("等待赔率")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    expect.stringContaining("/maps/2?as_of="),
    expect.any(Object),
  );

  fireEvent.click(screen.getByRole("button", { name: /Liquid.*Falcons/ }));

  expect(
    await screen.findByRole("heading", { name: "Liquid vs Falcons" }),
  ).toBeInTheDocument();
  expect(screen.getByText("直播流未就绪")).toBeInTheDocument();
  expect(screen.getByText("缺少完整赔率组")).toBeInTheDocument();
  expect(screen.getByText("未找到 as_of 之前的完整赔率组")).toBeInTheDocument();
});

test("renders the empty state", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(response({ ...page, items: [], total: 0 })),
  );
  renderApp();

  expect(await screen.findByText("当前没有实时比赛")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "重新读取" })).toBeEnabled();
});

test("shows the explainable strategy conclusion and evaluates without orders", async () => {
  const recommendation = {
    recommendation_id: 1,
    match_id: "rb-1001",
    map_number: 1,
    strategy_version: "live-strategy/1.0.0",
    action: "observe",
    recommended_side: "radiant",
    market_type: "winner",
    minimum_price: null,
    observed_price: 1.84,
    model_probability: null,
    market_probability: 0.52,
    edge: null,
    confidence: 0.7,
    risk_level: "medium",
    reasons: ["Signals support radiant, but no calibrated value edge exists."],
    warnings: ["strategy.model_probability_unavailable"],
    context_references: [{
      input_type: "odds",
      identifier: "rb-1001:group-1",
      observed_at: "2099-01-02T12:00:00Z",
    }],
    context_hash: "c".repeat(64),
    decided_at: "2099-01-02T12:00:09Z",
  };
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.startsWith("/api/matches?")) return Promise.resolve(response(page));
    if (url.includes("/draft/context?")) return Promise.resolve(response(draftContext()));
    if (url.includes("/draft?") || url.includes("/game-state?")) {
      return Promise.resolve(response(null));
    }
    if (url.includes("/strategy/latest")) {
      return Promise.resolve(response(recommendation));
    }
    if (url.includes("/rosh?")) {
      return Promise.resolve(response({
        analysis_id: 4,
        match_id: "rb-1001",
        map_number: 1,
        draft_version: 2,
        relative_advantage_score: 8.7,
        advantage_side: "radiant",
        confidence: 0.8,
        scoring_mode: "pure",
        player_coverage_count: 0,
        factors: ["Radiant scaling window"],
        formula_version: "dematus-rosh/test",
        source_observed_at: "2099-01-02T12:00:08Z",
        analyzed_at: "2099-01-02T12:00:08Z",
      }));
    }
    if (init?.method === "POST" && url.endsWith("/strategy/evaluate")) {
      return Promise.resolve(response({ ...recommendation, recommendation_id: 2 }));
    }
    return Promise.resolve(response(detailFor(0, 1)));
  });
  vi.stubGlobal("fetch", fetchMock);
  renderApp();

  expect(await screen.findByText("天辉 · 继续观察")).toBeInTheDocument();
  expect(screen.getByText(
    "Signals support radiant, but no calibrated value edge exists.",
  )).toBeInTheDocument();
  expect(screen.getByText("只保存建议，不创建订单")).toBeInTheDocument();
  expect(screen.getByText("天辉 · 8.7")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "运行策略评估" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
    "/api/matches/rb-1001/maps/1/strategy/evaluate",
    expect.objectContaining({ method: "POST" }),
  ));
});

test("renders the error state and retries", async () => {
  let liveRequests = 0;
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/api/health/components") return Promise.resolve(response([]));
    liveRequests += 1;
    return Promise.resolve(response(
      liveRequests === 1 ? { items: [] } : { ...page, items: [], total: 0 },
    ));
  });
  vi.stubGlobal("fetch", fetchMock);
  renderApp();

  fireEvent.click(await screen.findByRole("button", { name: "重试" }));

  expect(await screen.findByText("当前没有实时比赛")).toBeInTheDocument();
  expect(liveRequests).toBe(2);
});

test("validates and persists manual draft and game-state input", async () => {
  const slots = [
    ...[1, 2, 3, 4, 5].map((position) => ({
      canonical_team_id: 101,
      side: "radiant",
      position,
      hero_id: position,
      player_id: 100 + position,
    })),
    ...[1, 2, 3, 4, 5].map((position) => ({
      canonical_team_id: 202,
      side: "dire",
      position,
      hero_id: position + 5,
      player_id: 200 + position,
    })),
  ];
  const draft = (version: number, isLocked: boolean) => ({
    match_id: "rb-1001",
    map_number: 1,
    version,
    slots,
    source: version === 1 ? "manual" : "manual_correction",
    is_locked: isLocked,
    created_by: "operator",
    created_at: `2099-01-02T12:00:${version + 9}Z`,
  });
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.startsWith("/api/matches?")) return Promise.resolve(response(page));
    if (url.includes("/rosh?")) return Promise.resolve(response(null));
    if (url.includes("/strategy/latest")) return Promise.resolve(response(null));
    if (init?.method === "POST" && url.endsWith("/game-state/corrections")) {
      return Promise.resolve(response({
        snapshot_id: 1,
        match_id: "rb-1001",
        map_number: 1,
        game_time_seconds: 600,
        radiant_networth: 20_000,
        dire_networth: 18_500,
        networth_lead: 1_500,
        radiant_kills: 10,
        dire_kills: 7,
        source: "manual_correction",
        confidence: 1,
        captured_at: "2099-01-02T12:00:15Z",
        created_by: "operator",
      }));
    }
    if (init?.method === "POST" && url.endsWith("/draft/lock")) {
      return Promise.resolve(response(draft(2, true)));
    }
    if (init?.method === "POST" && url.endsWith("/draft")) {
      return Promise.resolve(response(draft(1, false)));
    }
    if (url.includes("/draft/context?")) {
      return Promise.resolve(response(draftContext()));
    }
    if (url.includes("/draft?") || url.includes("/game-state?")) {
      return Promise.resolve(response(null));
    }
    return Promise.resolve(response(detailFor(0, 1)));
  });
  vi.stubGlobal("fetch", fetchMock);
  renderApp();

  expect(await screen.findByRole("heading", { name: "人工阵容" })).toBeInTheDocument();
  expect(screen.getByText(/Canonical 101/)).toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: "天辉 1 号位选手" })).toHaveValue("101");

  fireEvent.click(screen.getByRole("button", { name: "选择 天辉 1 号位英雄" }));
  fireEvent.click(screen.getByRole("button", { name: "英雄 1" }));
  fireEvent.click(screen.getByRole("button", { name: "选择 天辉 2 号位英雄" }));
  expect(screen.getByRole("button", { name: "英雄 1" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "英雄 2" }));
  for (let position = 3; position <= 5; position += 1) {
    fireEvent.click(screen.getByRole("button", { name: `选择 天辉 ${position} 号位英雄` }));
    fireEvent.click(screen.getByRole("button", { name: `英雄 ${position}` }));
  }
  for (let position = 1; position <= 5; position += 1) {
    fireEvent.click(screen.getByRole("button", { name: `选择 夜魇 ${position} 号位英雄` }));
    fireEvent.click(screen.getByRole("button", { name: `英雄 ${position + 5}` }));
  }
  fireEvent.change(screen.getAllByRole("textbox", { name: "操作人" })[0], {
    target: { value: "operator" },
  });

  const saveButton = screen.getByRole("button", { name: "保存新版本" });
  await waitFor(() => expect(saveButton).toBeEnabled());
  fireEvent.click(saveButton);

  expect(await screen.findByText("版本 1 · 草稿")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/matches/rb-1001/maps/1/draft",
    expect.objectContaining({ method: "POST" }),
  );

  fireEvent.click(screen.getByRole("button", { name: "锁定阵容" }));
  expect(await screen.findByText("版本 2 · 已锁定")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "运行 R.O.S.H." })).toBeEnabled();

  const stateValues: Array<[string, string]> = [
    ["游戏时间（秒）", "600"],
    ["天辉经济", "20000"],
    ["夜魇经济", "18500"],
    ["天辉击杀", "10"],
    ["夜魇击杀", "7"],
  ];
  for (const [name, value] of stateValues) {
    fireEvent.change(screen.getByRole("textbox", { name }), { target: { value } });
  }
  fireEvent.change(screen.getAllByRole("textbox", { name: "操作人" })[1], {
    target: { value: "operator" },
  });
  fireEvent.click(screen.getByRole("button", { name: "追加修正" }));

  expect(await screen.findByText("人工修正 · 100%")).toBeInTheDocument();
  expect(screen.getByText("10 击杀 · 20,000 经济")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/matches/rb-1001/maps/1/game-state/corrections",
    expect.objectContaining({ method: "POST" }),
  );
}, 15_000);

test("opens prematch, replay, strategy history, and system health sections", async () => {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("status=prematch")) return Promise.resolve(response(prematchPage));
    if (url.startsWith("/api/matches?")) return Promise.resolve(response(page));
    if (url === "/api/replay?limit=50&offset=0") return Promise.resolve(response([]));
    if (url === "/api/strategy/history?limit=100&offset=0") return Promise.resolve(response([]));
    if (url === "/api/health/components") {
      return Promise.resolve(response([{
        component: "raybet_match_collector",
        status: "ok",
        heartbeat_at: "2099-01-02T12:00:09Z",
        last_success_at: "2099-01-02T12:00:09Z",
        last_error_at: null,
        error_code: null,
        details: { persisted: 2 },
      }]));
    }
    if (url.includes("/rosh?")) return Promise.resolve(response(null));
    if (url.includes("/strategy/latest")) return Promise.resolve(response(null));
    if (url.includes("/draft/context?")) return Promise.resolve(response(draftContext()));
    if (url.includes("/draft?") || url.includes("/game-state?")) return Promise.resolve(response(null));
    return Promise.resolve(response(detailFor(0, 1)));
  });
  vi.stubGlobal("fetch", fetchMock);
  renderApp();

  expect(await screen.findByRole("heading", { name: "Aurora vs Tundra" })).toBeInTheDocument();
  const prematchTab = screen.getByRole("tab", { name: "赛前预测" });
  const replayTab = screen.getByRole("tab", { name: "赛后复盘" });
  const strategyTab = screen.getByRole("tab", { name: "策略记录" });
  const healthTab = screen.getByRole("tab", { name: "系统状态" });
  expect(prematchTab).toBeEnabled();
  expect(replayTab).toBeEnabled();
  expect(strategyTab).toBeEnabled();
  expect(healthTab).toBeEnabled();

  fireEvent.click(prematchTab);
  expect(await screen.findByRole("heading", { name: "Aurora vs Tundra" })).toBeInTheDocument();
  expect(screen.getByText("赛前赔率")).toBeInTheDocument();
  expect(screen.getByText("observation-only", { exact: false })).toBeInTheDocument();

  fireEvent.click(replayTab);
  expect(await screen.findByRole("heading", { name: "赛后复盘" })).toBeInTheDocument();
  expect(await screen.findByText("暂无已确认复盘")).toBeInTheDocument();

  fireEvent.click(strategyTab);
  expect(await screen.findByRole("heading", { name: "策略记录" })).toBeInTheDocument();
  expect(await screen.findByText("暂无持久化策略记录")).toBeInTheDocument();

  fireEvent.click(healthTab);
  expect(await screen.findByRole("heading", { name: "系统状态" })).toBeInTheDocument();
  expect(screen.getByText("raybet_match_collector")).toBeInTheDocument();
  expect(screen.getByText("正常")).toBeInTheDocument();
});
