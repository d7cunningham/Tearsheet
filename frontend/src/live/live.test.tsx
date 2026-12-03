import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { ForwardTest, PaperPortfolio } from "../api";
import { ForwardTestPage } from "./ForwardTestPage";
import { PortfolioPage } from "./PortfolioPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const TEST: ForwardTest = {
  id: "t",
  status: "running",
  problem: null,
  name: "Idea",
  version: "v",
  started: "2026-12-01T22:30:00+00:00",
  last_day: "2026-12-01",
  days: 1,
  equity: 100_000,
  total_return: 0,
  source: "",
  code: "c",
  head: "abcdef",
  entries: 2,
  first_day: "2026-12-01",
  expected: {
    start: "2010-01-01",
    end: "2024-12-31",
    annual_return: 0.1,
    volatility: 0.2,
    sharpe: 0.5,
    max_drawdown: -0.3,
    low: [1],
    middle: [1],
    high: [1],
  },
  report: null,
  late: 0,
  waiting: { SPY: "move to 100.0% of the account" },
  decisions: [
    { day: "2026-12-01", logged: "2026-12-01T22:30:00+00:00", late: false, equity: 100_000, orders: {}, hash: "abcdef" },
  ],
};

const PORTFOLIO: PaperPortfolio = {
  id: "p",
  name: "Picks",
  created: "2026-12-01T10:00:00+00:00",
  as_of: "2026-12-01",
  equity: 1000,
  total_return: 0,
  positions: 0,
  initial_cash: 1000,
  benchmark: "SPY",
  cash: 1000,
  holdings: [],
  trades: [],
  report: null,
};

const job = (state: string) => ({ id: "j", kind: "download", state, progress: "", result: {}, error: null });

function open(path: string, respond: (url: string, options?: RequestInit) => Response) {
  const fetch = vi.fn(async (url: string, options?: RequestInit) => respond(url, options));
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/forward/:id" element={<ForwardTestPage />} />
        <Route path="/portfolios/:id" element={<PortfolioPage />} />
      </Routes>
    </MemoryRouter>,
  );
  return fetch;
}

test("a new forward test shows its first orders and log", async () => {
  open("/forward/t", () => Response.json(TEST));
  expect(await screen.findByText("move to 100.0% of the account")).toBeTruthy();
  expect(screen.getByText("The comparison starts after the next trading day.")).toBeTruthy();
  expect(screen.getByText("Hold cash")).toBeTruthy();
});

test("stopping a forward test takes two clicks", async () => {
  const fetch = open("/forward/t", () => Response.json(TEST));
  fireEvent.click(await screen.findByRole("button", { name: "Stop test" }));
  expect(fetch).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Stop for good" }));
  expect(fetch).toHaveBeenLastCalledWith("/api/forward/t/stop", expect.objectContaining({ method: "POST" }));
});

test("an altered record is not shown as a result", async () => {
  open("/forward/t", () => Response.json({ id: "t", status: "altered", problem: "Entry 3 was changed" }));
  expect(await screen.findByRole("heading", { name: "Record altered" })).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("Entry 3 was changed");
});

test("trading a new ticker downloads it first", async () => {
  let downloaded = false;
  const fetch = open("/portfolios/p", (url, options) => {
    if (url === "/api/data") {
      downloaded = true;
      return Response.json(job("done"));
    }
    if (options?.method === "POST") {
      if (!downloaded) return Response.json({ detail: "No cached prices" }, { status: 424 });
      const trade = { id: "1", ticker: "NVDA", shares: -2, entered: "", backdated: false, filled: null, price: null, part: 1 };
      return Response.json({ ...PORTFOLIO, trades: [trade] });
    }
    return Response.json(PORTFOLIO);
  });
  fireEvent.click((await screen.findAllByRole("button", { name: "Sell" }))[0] as HTMLElement);
  fireEvent.change(screen.getByLabelText("Ticker"), { target: { value: "nvda" } });
  fireEvent.change(screen.getByLabelText("Shares"), { target: { value: "2" } });
  fireEvent.submit(screen.getByLabelText("Ticker").closest("form") as HTMLFormElement);
  expect(await screen.findByText("Sell 2 NVDA")).toBeTruthy();
  expect(screen.getByText("At the next open")).toBeTruthy();
  const body = fetch.mock.calls.at(-1)?.[1]?.body as string;
  expect(JSON.parse(body)).toEqual({ ticker: "NVDA", shares: -2, day: null });
});

test("an order cut short by the available cash says so", async () => {
  const trade = { id: "1", ticker: "NVDA", shares: 99, entered: "", backdated: false, filled: "2024-01-12", price: 110 };
  open("/portfolios/p", () => Response.json({ ...PORTFOLIO, trades: [{ ...trade, part: 0.918 }] }));
  expect(await screen.findByText("(92% filled, cash ran out)")).toBeTruthy();
});
