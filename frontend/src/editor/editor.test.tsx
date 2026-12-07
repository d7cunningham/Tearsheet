import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import EditorPage from "./EditorPage";
import { RunSettings } from "./RunSettings";
import { DEFAULTS, toRequest } from "./settings";
import { className, fileName } from "./templates";

vi.mock("./CodeEditor", () => ({
  CodeEditor: (props: { value: string; onChange: (value: string) => void; problem: { line: number } | null }) => (
    <>
      <textarea aria-label="code" value={props.value} onChange={(e) => props.onChange(e.target.value)} />
      {props.problem && <p>Marked line {props.problem.line}</p>}
    </>
  ),
}));

interface Call {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: Record<string, unknown>;
}

const calls: Call[] = [];
type Reply = [number, unknown];
let replies: Record<string, Reply | Reply[]>;

const JOB = { id: "j", kind: "backtest", state: "done", progress: "", result: {}, error: null, error_line: null, missing_tickers: [] };
const FILE = { name: "idea", source: "old", version: "v1" };

beforeEach(() => {
  calls.length = 0;
  sessionStorage.clear();
  replies = {
    "GET /api/strategies/idea": [200, FILE],
    "PUT /api/strategies/idea": [200, { ...FILE, source: "new", version: "v2" }],
    "POST /api/runs": [202, { ...JOB, state: "queued" }],
    "GET /api/runs/j": [200, JOB],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options: RequestInit = {}) => {
      const method = options.method ?? "GET";
      calls.push({
        method,
        url,
        headers: (options.headers ?? {}) as Record<string, string>,
        body: JSON.parse((options.body as string | undefined) ?? "{}") as Record<string, unknown>,
      });
      const reply = replies[`${method} ${url}`];
      // A list is used up one reply at a time.
      const [status, body] = (Array.isArray(reply?.[0]) ? (reply as Reply[]).shift() : reply) as Reply ?? [404, {}];
      return Response.json(body, { status });
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function open() {
  render(
    <MemoryRouter initialEntries={["/strategies/idea"]}>
      <Routes>
        <Route path="/strategies/:name" element={<EditorPage />} />
      </Routes>
    </MemoryRouter>,
  );
  return (await screen.findByLabelText("code")) as HTMLTextAreaElement;
}

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const sent = (method: string, url: string) => calls.filter((c) => c.method === method && c.url === url);

test("running saves the code first, then runs exactly that code", async () => {
  fireEvent.change(await open(), { target: { value: "new" } });
  press("Backtest");
  await vi.waitFor(() => expect(sent("POST", "/api/runs")).toHaveLength(1));
  expect(sent("PUT", "/api/strategies/idea")[0]?.body).toEqual({ source: "new", based_on: "v1" });
  const run = sent("POST", "/api/runs")[0];
  expect(run?.body).toMatchObject({ source: "new", start: null, benchmark: "SPY", train_months: 36 });
  expect(run?.headers["X-Tearsheet"]).toBe("1");
});

test("marks the line an error came from", async () => {
  replies["GET /api/runs/j"] = [200, { ...JOB, state: "failed", error: "NameError: oops", error_line: 7 }];
  await open();
  press("Backtest");
  expect(await screen.findByText("NameError: oops")).toBeTruthy();
  expect(screen.getByText("Marked line 7")).toBeTruthy();
});

test("downloads missing data and then runs again", async () => {
  replies["GET /api/runs/j"] = [
    [200, { ...JOB, state: "failed", error: "No cached prices", missing_tickers: ["TLT"] }],
    [200, { ...JOB, kind: "download", result: { updates: [{ ticker: "TLT", kind: "prices", ok: true, message: "" }] } }],
    [200, JOB],
  ];
  replies["POST /api/data"] = [202, { ...JOB, kind: "download", state: "queued" }];
  await open();
  press("Backtest");
  fireEvent.click(await screen.findByRole("button", { name: "Download and try again" }));
  await vi.waitFor(() => expect(sent("POST", "/api/runs")).toHaveLength(2));
  expect(sent("POST", "/api/data")[0]?.body).toEqual({ tickers: ["TLT"] });
});

test("doesn't run or overwrite when the file changed elsewhere", async () => {
  replies["PUT /api/strategies/idea"] = [
    [409, { detail: "idea.py has been changed" }],
    [200, { ...FILE, source: "mine", version: "v3" }],
  ];
  fireEvent.change(await open(), { target: { value: "mine" } });
  press("Backtest");
  expect(await screen.findByText(/idea.py has been changed/)).toBeTruthy();
  expect(sent("POST", "/api/runs")).toHaveLength(0);

  replies["GET /api/strategies/idea"] = [200, { ...FILE, source: "theirs", version: "v2" }];
  press("Keep mine, replacing the file");
  await vi.waitFor(() => expect(screen.getByText("Saved")).toBeTruthy());
  expect(sent("PUT", "/api/strategies/idea")[1]?.body).toEqual({ source: "mine", based_on: "v2" });
});

test("can recreate a file that was deleted elsewhere", async () => {
  replies["PUT /api/strategies/idea"] = [
    [409, { detail: "changed or deleted" }],
    [200, { ...FILE, source: "mine", version: "v3" }],
  ];
  fireEvent.change(await open(), { target: { value: "mine" } });
  press("Save");
  await screen.findByText("changed or deleted");
  replies["GET /api/strategies/idea"] = [404, {}];
  press("Keep mine, replacing the file");
  await vi.waitFor(() => expect(screen.getByText("Saved")).toBeTruthy());
  expect(sent("PUT", "/api/strategies/idea")[1]?.body).toEqual({ source: "mine", based_on: null });
});

test("restores unsaved code, and still notices a newer file", async () => {
  fireEvent.change(await open(), { target: { value: "draft" } });
  cleanup();
  replies["GET /api/strategies/idea"] = [200, { ...FILE, source: "theirs", version: "v2" }];
  expect((await open()).value).toBe("draft");
  press("Save");
  await vi.waitFor(() => expect(sent("PUT", "/api/strategies/idea")).toHaveLength(1));
  expect(sent("PUT", "/api/strategies/idea")[0]?.body.based_on).toBe("v1");
});

test("turns the settings form into a request", () => {
  const request = toRequest({ ...DEFAULTS, start: "2010-01-01", spread: "0", testYears: "0.5" }, "x");
  expect(request).toMatchObject({
    start: "2010-01-01",
    end: null,
    train_months: 36,
    test_months: 6,
    settings: { initial_cash: 100_000, costs: { spread_bps: 0, slippage_bps: 1 } },
  });
});

test.each([
  { cash: "" },
  { cash: "0" },
  { spread: "-1" },
  { leverage: "abc" },
  { trainYears: "0" },
  { start: "2020-01-01", end: "2019-01-01" },
])("explains a bad setting: %o", (bad) => {
  expect(typeof toRequest({ ...DEFAULTS, ...bad }, "x")).toBe("string");
});

test("keeps the rarely changed settings folded away, and says when they differ", () => {
  const onChange = vi.fn();
  const { container, rerender } = render(<RunSettings form={DEFAULTS} onChange={onChange} />);
  const advanced = container.querySelector("details") as HTMLDetailsElement;
  expect(advanced.open).toBe(false);
  expect(screen.getByLabelText("Compare with")).toBeTruthy();

  rerender(<RunSettings form={{ ...DEFAULTS, leverage: "2", spread: "5", benchmark: "RSP" }} onChange={onChange} />);
  expect(screen.getByText("2 changed from the defaults")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Use the defaults" }));
  // Only the folded settings go back; the comparison stays as chosen.
  expect(onChange).toHaveBeenCalledWith({ ...DEFAULTS, benchmark: "RSP" });
});

test("makes valid file and class names", () => {
  expect(fileName("  2 Bond Switch! ")).toBe("bond_switch");
  expect(fileName("123")).toBe("");
  expect(className("bond_switch")).toBe("BondSwitch");
});
