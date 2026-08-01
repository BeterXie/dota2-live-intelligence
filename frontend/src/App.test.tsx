import { FluentProvider, webDarkTheme } from "@fluentui/react-components";
import { fireEvent, render, screen } from "@testing-library/react";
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
      updated_at: "2099-01-02T12:00:00Z",
      source: "raybet",
      latest_odds: {
        odds_group_id: "group-1",
        market_type: "map_winner",
        period: "map_1",
        observed_at: "2099-01-02T12:00:00Z",
        source: "raybet",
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

test("renders the error state and retries", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(response({ items: [] }))
    .mockResolvedValueOnce(response({ ...page, items: [], total: 0 }));
  vi.stubGlobal("fetch", fetchMock);
  renderApp();

  fireEvent.click(await screen.findByRole("button", { name: "重试" }));

  expect(await screen.findByText("当前没有实时比赛")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
