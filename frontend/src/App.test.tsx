import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Report } from "./api";
import { App } from "./App";

// The chart draws on a canvas, which the test environment doesn't have.
vi.mock("./report/TimeChart", () => ({
  TimeChart: (props: { label: string; log?: boolean }) => (
    <div>{`${props.label}${props.log ? " (log)" : ""}`}</div>
  ),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HEALTHY = { status: "ok", version: "1.2.3", storage_writable: true };

/** Renders the app with fake API responses. Anything not listed is a 404. */
function open(path: string, responses: Record<string, unknown> = {}) {
  const all: Record<string, unknown> = { "/api/health": HEALTHY, ...responses };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      all[url] !== undefined ? Response.json(all[url]) : new Response(null, { status: 404 }),
    ),
  );
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

const METRICS = {
  total_return: 0.5,
  annual_return: 0.1,
  volatility: 0.15,
  sharpe: 0.6,
  sortino: null,
  max_drawdown: { depth: -0.2, peak: "2024-01-02", trough: "2024-01-03", recovered: null },
  calmar: 0.5,
};

const REPORT: Report = {
  schema: 1,
  name: "MyIdea",
  created: "2024-02-01T00:00:00+00:00",
  start: "2024-01-02",
  end: "2024-01-03",
  source: "class MyIdea: ...",
  universe: ["SPY"],
  settings: {
    initial_cash: 100_000,
    fill_at: "open",
    delay: 1,
    max_leverage: 1,
    costs: { spread_bps: 2, slippage_bps: 1 },
  },
  warnings: [],
  open_orders: {},
  metrics: METRICS,
  activity: {
    trades: 0,
    turnover: 0,
    costs: 0,
    financing: 0,
    exposure: 0,
    closed_positions: 0,
    win_rate: null,
  },
  series: { dates: ["2024-01-02", "2024-01-03"], equity: [100_000, 150_000], drawdown: [0, 0] },
  years: [
    { year: 2024, months: [0.5, ...Array<null>(11).fill(null)], total: 0.5, benchmark: 0.1 },
  ],
  contributions: [],
  recent_trades: [],
  benchmark: null,
  attribution: null,
};

const FULL: Report = {
  ...REPORT,
  warnings: ["GONE has no prices"],
  open_orders: { SPY: "move to 100.0% of the account" },
  benchmark: { ticker: "SPY", metrics: { ...METRICS, annual_return: 0.08 }, beta: 0.9, correlation: 0.8 },
  attribution: {
    alpha: { name: "alpha", value: 0.02, standard_error: 0.02, t_stat: 1 },
    loadings: [{ name: "market", value: 0.9, standard_error: 0.01, t_stat: 90 }],
    r_squared: 0.8,
    days: 500,
    start: "2020-01-01",
    end: "2024-01-03",
  },
  contributions: [{ ticker: "SPY", profit: -1234, held: 1, weight: 0.5 }],
  recent_trades: [
    { date: "2024-01-03", ticker: "SPY", shares: -5, price: 10, commission: 0, cost: 0.01, reason: "order" },
  ],
};

test.each([
  [HEALTHY, "Connected"],
  [{ ...HEALTHY, status: "degraded" }, "Storage not writable"],
  [undefined, "Backend offline"],
])("shows backend status", async (health, expected) => {
  open("/", { "/api/health": health });
  expect(await screen.findByText(expected)).toBeTruthy();
});

test("shows a full report", async () => {
  open("/backtests/abc", { "/api/reports/abc": FULL });
  expect(await screen.findByText("$150,000")).toBeTruthy();
  for (const text of ["GONE has no prices", "Beta to SPY"]) {
    expect(screen.getByText(text)).toBeTruthy();
  }
  fireEvent.click(screen.getByRole("button", { name: "Log" }));
  expect(screen.getByText("Account value over time (log)")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Performance" }));
  expect(await screen.findByText(/too uncertain to tell apart from zero/)).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Trades" }));
  for (const text of ["−$1,234", "move to 100.0% of the account"]) {
    expect(await screen.findByText(text)).toBeTruthy();
  }
});

test("copes with a report that has no benchmark, factors or trades", async () => {
  open("/backtests/abc/trades", { "/api/reports/abc": REPORT });
  expect(await screen.findByText("No trades were made.")).toBeTruthy();
  expect(screen.getByText("None closed")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Summary" }));
  expect(await screen.findByText("Account value over time")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Warnings" })).toBeNull();
});

test("the start page offers both tools and explains how they work", async () => {
  open("/");
  expect(screen.getByRole("heading", { level: 2, name: "Algorithm backtester" })).toBeTruthy();
  expect(screen.getByRole("heading", { level: 2, name: "Equity research report" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Open the backtester" }).getAttribute("href")).toBe("/backtester");
  fireEvent.click(screen.getByRole("link", { name: "How it works →" }));
  expect(await screen.findByRole("heading", { level: 1, name: "How Tearsheet works" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Guide", current: "page" })).toBeTruthy();
});

test.each([
  ["/results", "Backtester"],
  ["/validation/old", "Backtester"],
  ["/portfolios", "Backtester"],
  ["/score/backtest", "Equity research"],
  ["/companies/AAA/score", "No report on AAA yet"],
])("sends the old address %s to %s", async (path, heading) => {
  open(path, { "/api/results": [], "/api/companies": [] });
  expect(await screen.findByRole("heading", { name: heading })).toBeTruthy();
});

test("the search box opens a company from anywhere", async () => {
  open("/data");
  const box = screen.getByRole("combobox");
  fireEvent.change(box, { target: { value: "brk.b" } });
  fireEvent.submit(screen.getByRole("search"));
  expect(await screen.findByRole("heading", { name: "No report on BRK.B yet" })).toBeTruthy();
});

test("says when a report doesn't exist", async () => {
  open("/backtests/missing");
  expect(await screen.findByText("Report not found")).toBeTruthy();
});
