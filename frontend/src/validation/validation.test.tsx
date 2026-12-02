import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Validation } from "../api";
import { ValidationPage } from "./ValidationPage";

vi.mock("../report/TimeChart", () => ({ TimeChart: (props: { label: string }) => <div>{props.label}</div> }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const metrics = (sharpe: number) => ({
  total_return: 0.5,
  annual_return: 0.1,
  volatility: 0.15,
  sharpe,
  sortino: null,
  max_drawdown: { depth: -0.2, peak: "2020-01-02", trough: "2020-01-03", recovered: null },
  calmar: 0.5,
});

const series = { dates: ["2020-01-02"], equity: [1] };
const REPORT: Validation = {
  name: "Idea",
  start: "2010-01-04",
  end: "2024-12-31",
  holdout_start: "2025-01-01",
  source: "code",
  settings: { initial_cash: 5, fill_at: "open", delay: 1, max_leverage: 1, costs: { spread_bps: 2, slippage_bps: 1 } },
  walk: { train_months: 36, test_months: 12 },
  warnings: [],
  benchmark: { ticker: "SPY", metrics: metrics(0.4) },
  metrics: metrics(0.51),
  variants: [
    { parameters: { window: 100 }, metrics: metrics(0.51) },
    { parameters: { window: 200 }, metrics: metrics(0.72) },
  ],
  walk_forward: {
    metrics: metrics(0.33),
    default_metrics: metrics(0.44),
    benchmark_metrics: metrics(0.45),
    folds: [
      {
        train_start: "2010-01-04",
        train_end: "2013-01-03",
        test_start: "2013-01-04",
        test_end: "2014-01-06",
        parameters: { window: 200 },
        train_sharpe: 1.23,
        test_sharpe: -0.45,
        test_return: -0.067,
      },
    ],
    series,
  },
  bootstrap: {
    paths: 2000,
    block_days: 21,
    annual_return: [0.01, 0.02, 0.03, 0.04, 0.05],
    sharpe: [0.1, 0.2, 0.3, 0.4, 0.5],
    max_drawdown: [-0.5, -0.4, -0.3, -0.2, -0.1],
    chance_of_loss: 0.04,
    chance_of_beating_benchmark: 0.38,
    series: { dates: ["2020-01-02"], actual: [1], low: [1], middle: [1], high: [1] },
  },
  deflated: { sharpe: 0.51, threshold: 0.12, probability: 0.87, trials: 9 },
};

function open(report: Validation, uses: object[] = []) {
  const fetch = vi.fn(async (url: string, _options?: RequestInit) => {
    if (url === "/api/validations/x") return Response.json(report);
    if (url === "/api/holdout") return Response.json({ start: "2025-01-01", uses });
    return Response.json({ detail: "stop here" }, { status: 400 });
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/validation/x"]}>
      <Routes>
        <Route path="/validation/:id" element={<ValidationPage />} />
      </Routes>
    </MemoryRouter>,
  );
  return fetch;
}

test("shows every check", async () => {
  open(REPORT);
  expect(await screen.findByText("87% confidence that its true Sharpe ratio is above that bar")).toBeTruthy();
  expect(screen.getByText(/lost money in 4% of them and ended ahead of SPY in 38%/)).toBeTruthy();
  const step = screen.getByText("4 Jan 2013 to 6 Jan 2014").closest("tr") as HTMLElement;
  expect(within(step).getAllByRole("cell").map((c) => c.textContent)).toEqual([
    "4 Jan 2010 to 3 Jan 2013",
    "4 Jan 2013 to 6 Jan 2014",
    "window 200",
    "1.23",
    "−0.45",
    "−6.7%",
  ]);
  // Versions are ranked, with the default still marked.
  const versions = screen.getAllByRole("rowheader", { name: /^window/ }).map((cell) => cell.textContent);
  expect(versions).toEqual(["window 200", "window 100 (default)"]);
});

test("explains checks that couldn't run", async () => {
  open({ ...REPORT, walk_forward: null, deflated: null, benchmark: null, variants: REPORT.variants.slice(0, 1) });
  expect(await screen.findByText(/Add a grid to the strategy/)).toBeTruthy();
  expect(screen.getByText(/never traded, so there is nothing to test/)).toBeTruthy();
});

test("the holdout needs a deliberate step and warns about earlier looks", async () => {
  const fetch = open(REPORT, [
    { time: "2026-11-02T10:00:00+00:00", strategy: "Idea", code: "a" },
    { time: "2026-11-01T10:00:00+00:00", strategy: "Other", code: "b" },
  ]);
  expect(await screen.findByText(/already been tested on the holdout once, first on 2 Nov 2026/)).toBeTruthy();
  const button = screen.getByRole("button", { name: "Test on the holdout" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  expect(await screen.findByText("stop here")).toBeTruthy();
  const body = JSON.parse(fetch.mock.calls.at(-1)?.[1]?.body as string) as object;
  expect(body).toEqual({ kind: "holdout", source: "code", settings: REPORT.settings, benchmark: "SPY" });
});
