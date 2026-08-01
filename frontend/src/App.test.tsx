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
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response(page)));
  renderApp();

  expect(await screen.findByRole("heading", { name: "Aurora vs Tundra" })).toBeInTheDocument();
  expect(screen.getByText("来源 PostgreSQL / raybet")).toBeInTheDocument();
  expect(screen.getByText("map_winner / map_1")).toBeInTheDocument();
  expect(screen.getAllByText("就绪").length).toBeGreaterThanOrEqual(2);

  fireEvent.click(screen.getByRole("button", { name: /Liquid.*Falcons/ }));

  expect(screen.getByRole("heading", { name: "Liquid vs Falcons" })).toBeInTheDocument();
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
