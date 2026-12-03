import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Report, Result } from "../api";
import { groupResults } from "./group";
import { Progress } from "./Progress";
import { ResultsPage } from "./ResultsPage";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

function result(id: string, kind: Result["kind"], version = "new", name = "Idea"): Result {
  return {
    id,
    kind,
    name,
    version,
    created: "2026-12-02T10:00:00+00:00",
    start: "2010-01-04",
    end: "2024-12-31",
    annual_return: 0.1,
    sharpe: 0.5,
    max_drawdown: -0.2,
    saw_holdout: false,
    ...(kind === "validation" && { walk_forward_sharpe: 0.33, deflated_probability: 0.9 }),
  };
}

function serve(results: Result[]) {
  const fetch = vi.fn(async (url: string, options?: RequestInit) => {
    if (options?.method === "DELETE") return new Response(null, { status: 204 });
    if (url === "/api/results") return Response.json(results);
    if (url === "/api/strategies") return Response.json([{ name: "idea", summary: "", modified: "", version: "" }]);
    if (url === "/api/holdout") return Response.json({ start: "2025-01-01", uses: [] });
    return Response.json({ detail: "stop here" }, { status: 400 });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const step = (name: string) =>
  screen.getAllByRole("listitem").find((item) => item.textContent?.startsWith(name)) as HTMLElement;

test("only results from the latest version count as done", () => {
  const [idea, other] = groupResults([
    result("e", "backtest"),
    result("d", "backtest", "x", "Other"),
    result("c", "backtest"),
    result("b", "holdout", "old"),
    result("a", "validation", "old"),
  ]);
  expect(idea?.current.map((r) => r.id)).toEqual(["e", "c"]);
  expect(idea?.earlier.map((r) => r.id)).toEqual(["b", "a"]);
  expect(idea?.steps).toEqual({ backtest: result("e", "backtest") });
  expect(other?.name).toBe("Other");
});

test("groups results and updates the steps after deleting one", async () => {
  const fetch = serve([result("v", "validation"), result("b", "backtest"), result("o", "backtest", "old")]);
  render(<ResultsPage />, { wrapper: MemoryRouter });
  const group = within(await screen.findByRole("region", { name: "Idea" }));
  expect(step("Validation").textContent).toContain("Walk-forward Sharpe 0.33");
  expect(group.getByText("Earlier versions (1)")).toBeTruthy();
  expect((await group.findByRole("link", { name: "Edit strategy" })).getAttribute("href")).toBe("/strategies/idea");

  const deletes = () => fetch.mock.calls.filter(([, options]) => options?.method === "DELETE").map(([url]) => url);
  fireEvent.click(group.getByRole("button", { name: /^Delete Idea validation/ }));
  expect(deletes()).toEqual([]);
  fireEvent.click(group.getByRole("button", { name: /^Delete Idea validation.*for good$/ }));
  await vi.waitFor(() => expect(step("Validation").textContent).toContain("Not run"));
  expect(deletes()).toEqual(["/api/validations/v"]);
});

const REPORT = {
  source: "code",
  settings: { initial_cash: 5 },
  start: "2010-01-04",
  end: "2024-12-31",
  benchmark: null,
} as unknown as Report;

function openProgress(id: string) {
  render(
    <MemoryRouter>
      <Routes>
        <Route path="*" element={<Progress id={id} report={REPORT} />} />
      </Routes>
    </MemoryRouter>,
  );
}

test("validates exactly what a backtest ran", async () => {
  const fetch = serve([result("b", "backtest"), result("v", "validation", "old")]);
  localStorage.setItem("tearsheet.run", JSON.stringify({ trainYears: "5" }));
  openProgress("b");
  fireEvent.click(await screen.findByRole("button", { name: "Validate" }));
  expect(await screen.findByText("stop here")).toBeTruthy();
  const body = JSON.parse(fetch.mock.calls.at(-1)?.[1]?.body as string) as object;
  expect(body).toEqual({ ...REPORT, benchmark: undefined, kind: "validation", train_months: 60, test_months: 12 });
});

test("links a report to its validation, and says when the strategy has moved on", async () => {
  serve([result("n", "backtest"), result("v", "validation", "old"), result("o", "backtest", "old")]);
  openProgress("o");
  const link = await screen.findByRole("link", { name: "Validation" });
  expect(link.getAttribute("href")).toBe("/validation/v");
  expect(screen.queryByRole("button", { name: "Validate" })).toBeNull();
  expect(screen.getByText(/earlier version/)).toBeTruthy();
});

test("a forward test started from a holdout expects what the validation found", async () => {
  const fetch = serve([]);
  fetch.mockImplementation(async (url: string, options?: RequestInit) => {
    if (url === "/api/forward" && !options?.method) return Response.json({ tests: [], deleted: [] });
    if (url === "/api/results") return Response.json([result("h", "holdout"), result("v", "validation")]);
    return Response.json({ detail: "stop here" }, { status: 400 });
  });
  openProgress("h");
  fireEvent.click(await screen.findByRole("button", { name: "Start forward test" }));
  expect(await screen.findByText("stop here")).toBeTruthy();
  const body = JSON.parse(fetch.mock.calls.at(-1)?.[1]?.body as string) as object;
  expect(body).toEqual({ kind: "validation", report_id: "v" });
});
