import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { ForwardSummary, Metrics, OutOfSample, Report, Result, Robustness } from "../api";
import { BacktesterPage } from "../backtester/BacktesterPage";
import { toneOf } from "../parts";
import { findForward, judge, ReportPage } from "./ReportPage";
import { describeParameters } from "./Robustness";

vi.mock("./TimeChart", () => ({ TimeChart: (props: { label: string }) => <div>{props.label}</div> }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const METRICS: Metrics = {
  total_return: 0.5,
  annual_return: 0.1,
  volatility: 0.15,
  sharpe: 0.6,
  sortino: null,
  max_drawdown: { depth: -0.2, peak: "2024-01-02", trough: "2024-01-03", recovered: null },
  calmar: 0.5,
};
const SERIES = { dates: ["2024-01-02"], equity: [100_000], drawdown: [0] };

const CHECKS: Robustness = {
  reason: null,
  walk: { train_months: 36, test_months: 12 },
  benchmark: { ticker: "SPY", metrics: METRICS },
  metrics: METRICS,
  variants: [
    { parameters: { window: 200 }, metrics: METRICS },
    { parameters: { window: 50 }, metrics: { ...METRICS, sharpe: 0.9 } },
  ],
  walk_forward: {
    metrics: { ...METRICS, sharpe: 0.42 },
    default_metrics: METRICS,
    benchmark_metrics: METRICS,
    folds: [
      {
        train_start: "2010-01-04",
        train_end: "2012-12-31",
        test_start: "2013-01-02",
        test_end: "2013-12-31",
        parameters: { window: 50 },
        train_sharpe: 1.1,
        test_sharpe: -0.3,
        test_return: -0.04,
      },
    ],
    series: { dates: ["2013-01-02"], equity: [100_000] },
  },
  bootstrap: {
    paths: 2000,
    block_days: 21,
    annual_return: [0, 0.05, 0.1, 0.15, 0.2],
    sharpe: [0, 0.3, 0.6, 0.9, 1.2],
    max_drawdown: [-0.5, -0.4, -0.3, -0.2, -0.1],
    chance_of_loss: 0.03,
    chance_of_beating_benchmark: 0.41,
    series: { dates: ["2010-01-04"], actual: [1], low: [1], middle: [1], high: [1] },
  },
  probabilistic: { sharpe: 0.6, probability: 0.97, benchmark_sharpe: 0.5, benchmark_probability: 0.61, versions: 12 },
  costs: [0, 5, 50].map((cost_bps) => ({ cost_bps, metrics: { ...METRICS, sharpe: 0.6 - cost_bps / 50 } })),
};

const REPORT: Report = {
  schema: 1,
  name: "Idea",
  created: "2026-12-01T00:00:00+00:00",
  start: "2010-01-04",
  end: "2024-12-31",
  source: "",
  universe: ["SPY"],
  settings: { initial_cash: 100_000, fill_at: "open", delay: 1, max_leverage: 1, costs: { spread_bps: 2, slippage_bps: 1 } },
  warnings: [],
  open_orders: {},
  metrics: METRICS,
  activity: { trades: 0, turnover: 0, costs: 0, financing: 0, exposure: 0, closed_positions: 0, win_rate: null },
  series: SERIES,
  years: [],
  contributions: [],
  recent_trades: [],
  benchmark: null,
  attribution: null,
  robustness: CHECKS,
};

const LATER: OutOfSample = {
  created: "2026-12-02T00:00:00+00:00",
  start: "2025-01-02",
  end: "2026-12-01",
  metrics: { ...METRICS, sharpe: 0.31 },
  benchmark: null,
  series: SERIES,
  warnings: ["This is the first out-of-sample test of Idea."],
  looks: 1,
};

const RESULT: Result = {
  id: "r",
  name: "Idea",
  version: "v",
  created: "2026-12-01T00:00:00+00:00",
  start: "2010-01-04",
  end: "2024-12-31",
  annual_return: 0.1,
  sharpe: 0.6,
  max_drawdown: -0.2,
  saw_holdout: false,
  walk_forward_sharpe: 0.42,
  out_of_sample_sharpe: null,
};

const job = (result: object) => ({ id: "j", kind: "x", state: "done", progress: "", result, error: null });

function open(path: string, answers: Record<string, unknown>) {
  const all: Record<string, unknown> = {
    "/api/reports/r": REPORT,
    "/api/results": [RESULT],
    "/api/strategies": [],
    "/api/forward": { tests: [], deleted: [] },
    "/api/holdout": { start: "2025-01-01", uses: [] },
    ...answers,
  };
  const fetch = vi.fn(async (url: string, options?: RequestInit) => {
    const answer = all[`${options?.method ?? "GET"} ${url}`] ?? all[url];
    if (answer === undefined) return new Response(null, { status: options?.method === "DELETE" ? 204 : 404 });
    return Response.json(typeof answer === "function" ? (answer as () => unknown)() : answer);
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/backtester" element={<BacktesterPage />} />
        <Route path="/backtests/:id/:tab?" element={<ReportPage />} />
        <Route path="/forward/:id" element={<p>Forward test page</p>} />
      </Routes>
    </MemoryRouter>,
  );
  return fetch;
}

// Robustness

test("the checks are a tab of every backtest", async () => {
  // The old address of the tab leads to the merged one.
  open("/backtests/r/robustness", {});
  expect(await screen.findByRole("link", { name: "Validation", current: "page" })).toBeTruthy();
  expect(await screen.findByText(/lost money in 3% of them and ended ahead of SPY in 41%/)).toBeTruthy();
  const sure = screen.getByText(/97% confidence that the true one is above zero/).parentElement;
  expect(sure?.textContent).toContain("and 61% that it is above the 0.50 of SPY");
  expect(screen.getByText(/12 versions of this strategy have been tried/)).toBeTruthy();
  const versions = screen.getByText("Parameters").closest("table") as HTMLTableElement;
  expect([...versions.rows].slice(1).map((row) => row.cells[0]?.textContent)).toEqual(["window 50", "window 200 (default)"]);
});

test("the backtest's own cost is placed among the others", async () => {
  open("/backtests/r/robustness", {});
  const table = (await screen.findByText("Cost of each trade")).closest("table") as HTMLTableElement;
  const rows = [...table.rows].slice(1).map((row) => [row.cells[0]?.textContent, row.cells[1]?.textContent]);
  expect(rows).toEqual([
    ["0 bp, or $0 on $10,000", "0.60"],
    ["2 bp, or $2 on $10,000 (this backtest)", "0.60"],
    ["5 bp, or $5 on $10,000", "0.50"],
    ["50 bp, or $50 on $10,000", "\u22120.40"],
  ]);
});

test("checks from before the probabilistic Sharpe ratio ask for another run", async () => {
  const { probabilistic: _, costs: __, ...older } = CHECKS;
  open("/backtests/r/robustness", { "/api/reports/r": { ...REPORT, robustness: older } });
  expect(await screen.findByText(/Run the strategy again to get this/)).toBeTruthy();
  expect(screen.queryByText("Cost of each trade")).toBeNull();
});

test("the same tickers held equally are a comparison", async () => {
  open("/backtests/r", { "/api/reports/r": { ...REPORT, equal_weight: { ...METRICS, annual_return: 0.1234 } } });
  expect(await screen.findByText("Same tickers, held equally")).toBeTruthy();
  expect(screen.getByText("12.3%")).toBeTruthy();
});

test.each<[Report["robustness"], RegExp]>([
  [undefined, /Run the strategy again/],
  [{ reason: "Validation needs at least 252 trading days" }, /couldn't run: Validation needs/],
  [{ ...CHECKS, walk_forward: null, variants: [], probabilistic: null }, /Add a grid/],
  [{ ...CHECKS, walk_forward: null }, /enough history to train on 3 years/],
])("missing checks are explained: %#", async (robustness, text) => {
  open("/backtests/r/robustness", { "/api/reports/r": { ...REPORT, robustness } });
  expect(await screen.findByText(text)).toBeTruthy();
});

test("parameters are described", () => {
  expect(describeParameters({ window: 50, long: true })).toBe("window 50, long true");
  expect(describeParameters({})).toBe("Default");
});

// Out-of-sample

test("testing out of sample adds the result to the same report", async () => {
  let tested = false;
  const fetch = open("/backtests/r/out-of-sample", {
    "POST /api/reports/r/out-of-sample": () => {
      tested = true;
      return job({ report_id: "r" });
    },
    "/api/reports/r": () => (tested ? { ...REPORT, out_of_sample: LATER } : REPORT),
    "/api/holdout": () => ({
      start: "2025-01-01",
      uses: tested ? [{ time: "2026-12-01T00:00:00+00:00", strategy: "Idea", code: "x" }] : [],
    }),
  });
  expect(await screen.findByText("Not tested yet")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Test on 1 Jan 2025 to now" }));
  const heading = await screen.findByRole("heading", { name: "Backtest against out-of-sample" });
  const section = heading.closest("section") as HTMLElement;
  const row = within(section).getByRole("row", { name: /^Sharpe ratio/ }) as HTMLTableRowElement;
  expect([...row.cells].map((cell) => cell.textContent)).toEqual(["Sharpe ratio", "0.60", "0.31"]);
  expect(await screen.findByText(/tested there once/)).toBeTruthy();
  expect(fetch.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(1);
});

test("earlier looks of the same strategy are shown before another", async () => {
  const uses = [
    { time: "2026-12-01T00:00:00+00:00", strategy: "Other", code: "x" },
    { time: "2026-11-02T00:00:00+00:00", strategy: "Idea", code: "y" },
    { time: "2026-10-01T00:00:00+00:00", strategy: "Idea", code: "x" },
  ];
  open("/backtests/r/out-of-sample", { "/api/holdout": { start: "2025-01-01", uses } });
  expect(await screen.findByText(/tested there 2 times, first on 1 Oct 2026/)).toBeTruthy();
});

test("the summary reads the checks in one line", async () => {
  open("/backtests/r", {});
  const verdict = (await screen.findByRole("heading", { name: "Validation" })).closest("section");
  expect(verdict?.textContent).toContain(judge(CHECKS).reason);
  expect(verdict?.textContent).toContain("hasn't been tested out of sample yet");
});

test.each<[number | null, number, string]>([
  [0.9, 0.97, "Holds up"],
  [0.3, 0.97, "Mixed"],
  [0.9, 0.85, "Mixed"],
  [-0.1, 0.97, "Weak"],
  [0.9, 0.5, "Weak"],
])("a walk-forward Sharpe of %s with %s confidence is judged %s", (walk, sure, label) => {
  const metrics = { ...CHECKS.metrics, sharpe: 1 };
  const walked = CHECKS.walk_forward && { ...CHECKS.walk_forward, metrics: { ...metrics, sharpe: walk } };
  const probabilistic = CHECKS.probabilistic && { ...CHECKS.probabilistic, probability: sure };
  expect(judge({ ...CHECKS, metrics, walk_forward: walked, probabilistic }).label).toBe(label);
});

// Forward tests

test("a forward test starts from the report", async () => {
  const fetch = open("/backtests/r", { "POST /api/forward": job({ forward_id: "f" }) });
  fireEvent.click(await screen.findByRole("button", { name: "Start forward test" }));
  expect(await screen.findByText("Forward test page")).toBeTruthy();
  const call = fetch.mock.calls.find(([, options]) => options?.method === "POST");
  expect(JSON.parse(call?.[1]?.body as string)).toEqual({ report_id: "r" });
});

test("a running forward test of the same version is opened instead", async () => {
  const test: ForwardSummary = { id: "f", status: "running", problem: null, version: "v" };
  open("/backtests/r", { "/api/forward": { tests: [test], deleted: [] } });
  expect((await screen.findByRole("link", { name: "Open forward test" })).getAttribute("href")).toBe("/forward/f");
});

test("the running test of a version comes before stopped ones", () => {
  const tests: ForwardSummary[] = [
    { id: "altered", status: "altered", problem: "x" },
    { id: "stopped", status: "stopped", problem: null, version: "v" },
    { id: "running", status: "running", problem: null, version: "v" },
  ];
  expect(findForward(tests, "v")?.id).toBe("running");
  expect(findForward(tests.slice(0, 2), "v")?.id).toBe("stopped");
  expect(findForward(tests, undefined)).toBeUndefined();
});

// The backtester page

test("every backtest is one line with all of its checks, and can be deleted", async () => {
  const old: Result = { ...RESULT, id: "o", name: "Older", saw_holdout: true, walk_forward_sharpe: undefined };
  const fetch = open("/backtester", { "/api/results": [RESULT, old] });
  const row = (await screen.findByRole("link", { name: "Idea" })).closest("tr") as HTMLTableRowElement;
  expect([...row.cells].slice(2, 7).map((cell) => cell.textContent)).toEqual(["+10.0%", "0.60", "−20.0%", "0.42", "–"]);
  expect(screen.getByText(/Ran into the out-of-sample period/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Delete Idea backtest from 1 Dec 2026" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete Idea backtest from 1 Dec 2026 for good" }));
  await vi.waitFor(() => expect(screen.queryByRole("link", { name: "Idea" })).toBeNull());
  expect(fetch).toHaveBeenCalledWith("/api/reports/r", expect.objectContaining({ method: "DELETE" }));
  expect(screen.getByRole("link", { name: "Older" })).toBeTruthy();
});

test("the form for a new strategy opens on request", async () => {
  open("/backtester", {});
  expect(screen.queryByLabelText("Name")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "New strategy" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Bond Switch" } });
  expect(screen.getByText("Saved as strategies/bond_switch.py")).toBeTruthy();
});

test("a figure is only coloured when it doesn't show as zero", () => {
  expect([toneOf(0.004, 0), toneOf(0.006, 0), toneOf(-0.006, 0)]).toEqual(["", "gain", "loss"]);
  expect([toneOf(0.0004), toneOf(0.0006), toneOf(null)]).toEqual(["", "gain", ""]);
});
