import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Assumptions, CashFlowModel, Company, FiscalYear, PeerRow } from "../api";
import { CompaniesPage } from "./CompaniesPage";
import { CompanyPage } from "./CompanyPage";
import { shorten } from "./Filings";

vi.mock("../report/TimeChart", () => ({ TimeChart: (props: { label: string }) => <div>{props.label}</div> }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE: Assumptions = {
  growth: 0.077,
  terminal_growth: 0.025,
  margin: 0.3,
  tax_rate: 0.16,
  wacc: 0.0984,
  capex: 0.02,
  depreciation: 0.02,
  working_capital: -0.05,
};

const YEAR: FiscalYear = {
  end: "2025-09-27",
  revenue: 100e9,
  gross_margin: 0.4,
  operating_income: 30e9,
  operating_margin: 0.3,
  net_income: 25e9,
  net_margin: 0.25,
  operating_cash_flow: 28e9,
  free_cash_flow: -2e9,
  cash_conversion: 1,
  return_on_equity: null,
  capex: 3e9,
  research: null,
  dividends: 1e9,
  buybacks: 5e9,
  acquisitions: null,
};

const PEER: PeerRow = {
  ticker: "AAA",
  name: "Example Inc",
  market_cap: 2e12,
  enterprise_value: 2e12,
  pe: 30,
  ev_ebitda: 20,
  ps: 8,
  pb: null,
  fcf_yield: 0.03,
  growth: 0.1,
  operating_margin: 0.3,
};

const MODEL: CashFlowModel = {
  reason: null,
  capital: {
    risk_free: 0.05,
    beta: 1,
    equity_premium: 0.05,
    cost_of_equity: 0.1,
    cost_of_debt: 0.06,
    equity_weight: 0.98,
    wacc: 0.0984,
  },
  start: { revenue: 100e9, margin: 0.3, net_claims: -10e9, shares: 1e9 },
  assumptions: BASE,
  result: {
    years: [],
    terminal_value: 90e9,
    enterprise_value: 160e9,
    equity_value: 170e9,
    per_share: 170,
    terminal_share: 0.56,
  },
  sensitivity: { rates: [0.09], growths: [0.025], values: [[null]] },
  implied_growth: 0.21,
  scenarios: [
    { name: "bear", assumptions: { ...BASE, growth: 0.02 }, per_share: 100 },
    { name: "base", assumptions: BASE, per_share: 170 },
    { name: "bull", assumptions: { ...BASE, growth: 0.15 }, per_share: 280 },
  ],
};

const NOBODY = { people: 0, trades: 0, value: 0, planned_value: 0 };

const COMPANY: Company = {
  ticker: "AAA",
  name: "Example Inc",
  created: "2026-12-01T10:00:00+00:00",
  peers_chosen: false,
  warnings: ["BBB is left out"],
  notes: { thesis: "", catalysts: "", risks: "", assumptions: null, updated: null },
  snapshot: {
    price: 200,
    price_date: "2026-12-01",
    sector: "Technology",
    industry: "Computers",
    exchange: "Nasdaq",
    shares: 1e9,
    low: 150,
    high: 220,
    return_year: -0.05,
    market_return_year: 0.1,
    dividend_yield: 0.01,
    period_end: "2026-09-26",
    multiples: PEER,
    debt: 1e9,
    cash: 11e9,
  },
  prices: { dates: ["2026-12-01"], company: [100], market: [100] },
  valuation: MODEL,
  comps: {
    used: ["pe", "ev_ebitda", "ps"],
    rows: [{ ...PEER, ticker: "CCC", name: "Other Inc" }],
    own: PEER,
    median: { pe: 30, ev_ebitda: 20, ps: 8, pb: null, growth: 0.1, operating_margin: 0.3 },
    implied: [],
  },
  business: {
    latest: YEAR,
    years: [YEAR],
    breakdowns: [
      {
        axis: "region",
        years: ["2024-09-28", "2025-09-27"],
        totals: [80e9, 100e9],
        rows: [{ name: "Europe", values: [20e9, 25e9] }],
      },
    ],
  },
  filings: {
    texts: [
      {
        form: "10-K",
        filed: "2025-10-31",
        period: "2025-09-27",
        previous_filed: "2024-11-01",
        link: "https://www.sec.gov/new",
        previous_link: "https://www.sec.gov/old",
        sections: [
          {
            name: "Risk factors",
            similarity: 0.99,
            words: 1000,
            words_before: 900,
            words_added: 120,
            words_removed: 20,
            total_changes: 6,
            changes: [
              {
                kind: "reworded",
                words: 2,
                pieces: [
                  { kind: "removed", text: "Europe" },
                  { kind: "added", text: "Asia" },
                ],
              },
              ...["one", "two", "three", "four", "five"].map((text) => ({
                kind: "added" as const,
                words: 1,
                pieces: [{ kind: "added" as const, text }],
              })),
            ],
          },
        ],
        skipped: ["Management discussion"],
      },
    ],
    insiders: { since: "2025-12-01", filings: 0, bought: NOBODY, sold: NOBODY, trades: [] },
    ownership: null,
    events: [{ filed: "2026-10-30", events: ["Results of operations"], link: "https://www.sec.gov/8k" }],
    quality: [
      { name: "Accruals", status: "ok", detail: "" },
      { name: "Inventory", status: "flag", detail: "Inventory changed by +155%." },
    ],
  },
};

const JOB = { id: "j", kind: "company", state: "done", progress: "", result: { ticker: "AAA" }, error: null };

/** Answers with the company, whatever `respond` returns, or a finished job for a rebuild. */
function open(path: string, company = COMPANY, respond: (url: string, body: unknown) => unknown = () => undefined) {
  const fetch = vi.fn(async (url: string, options?: RequestInit) => {
    const body: unknown = options?.body ? JSON.parse(options.body as string) : undefined;
    const answer = respond(url, body);
    if (answer instanceof Response) return answer;
    if (answer !== undefined) return Response.json(answer);
    if (url === "/api/companies") return Response.json(options?.method === "POST" ? JOB : []);
    return Response.json(company);
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/companies" element={<CompaniesPage />} />
        <Route path="/companies/:ticker/:tab?" element={<CompanyPage />} />
      </Routes>
    </MemoryRouter>,
  );
  return fetch;
}

const posted = (fetch: ReturnType<typeof open>, url: string) =>
  fetch.mock.calls.filter(([called, options]) => called === url && options?.body).map(([, o]) => JSON.parse(o?.body as string));

test("creating a report opens it", async () => {
  const fetch = open("/companies");
  fireEvent.change(screen.getByLabelText("Ticker"), { target: { value: "aaa" } });
  fireEvent.click(screen.getByRole("button", { name: "Create report" }));
  expect(await screen.findByRole("heading", { name: "Example Inc AAA" })).toBeTruthy();
  expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "AAA" }]);
});

test("the summary shows the range, warnings and flags", async () => {
  open("/companies/AAA");
  expect(await screen.findByText("$100 to $280")).toBeTruthy();
  for (const text of ["BBB is left out", "−5.0%", "$2.00T"]) expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  expect(screen.getByText(/Flagged: inventory/)).toBeTruthy();
});

test("changing an assumption asks for a new value, and it can be kept", async () => {
  const fetch = open("/companies/AAA/valuation", COMPANY, (url, body) => {
    if (url.endsWith("/valuation")) return { ...MODEL, result: { ...MODEL.result, per_share: 321 } };
    if (url.endsWith("/notes")) return { ...(body as object), updated: "2026-12-02T10:00:00+00:00" };
  });
  expect(await screen.findByText("$170.00")).toBeTruthy();
  expect(screen.getByText("Plus net cash")).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/Revenue growth/), { target: { value: "12.5" } });
  expect(await screen.findByText("$321.00")).toBeTruthy();
  expect(posted(fetch, "/api/companies/AAA/valuation")).toEqual([{ ...BASE, growth: 0.125 }]);

  fireEvent.click(screen.getByRole("button", { name: "Save as my case" }));
  expect(await screen.findByRole("button", { name: "Saved as my case" })).toBeTruthy();
  expect(posted(fetch, "/api/companies/AAA/notes")[0].assumptions.growth).toBe(0.125);
  fireEvent.click(screen.getByRole("button", { name: "Base" }));
  expect(await screen.findByText("$170.00")).toBeTruthy();
});

test("impossible assumptions are explained and can't be kept", async () => {
  open("/companies/AAA/valuation", COMPANY, (url) =>
    url.endsWith("/valuation") ? Response.json({ detail: "The discount rate must be higher" }, { status: 400 }) : undefined,
  );
  fireEvent.change(await screen.findByLabelText(/Discount rate/), { target: { value: "1" } });
  expect((await screen.findByRole("alert")).textContent).toBe("The discount rate must be higher");
  expect(screen.getByRole("button", { name: "Save as my case" }).hasAttribute("disabled")).toBe(true);
  fireEvent.change(screen.getByLabelText(/Discount rate/), { target: { value: "" } });
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Every assumption needs a number."));
});

test("other companies can be compared", async () => {
  const fetch = open("/companies/AAA/valuation");
  fireEvent.click(await screen.findByRole("button", { name: "Change companies" }));
  const field = screen.getByLabelText("Tickers, up to 15");
  expect((field as HTMLInputElement).value).toBe("CCC");
  fireEvent.change(field, { target: { value: "ddd, eee  fff" } });
  fireEvent.click(screen.getByRole("button", { name: "Compare" }));
  await waitFor(() =>
    expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "AAA", peers: ["DDD", "EEE", "FFF"] }]),
  );
});

test("a bank has a reason instead of a model", async () => {
  open("/companies/AAA/valuation", { ...COMPANY, valuation: { reason: "Not used for banks." } });
  expect(await screen.findByText("Not used for banks.")).toBeTruthy();
  expect(screen.queryByLabelText(/Revenue growth/)).toBeNull();
});

test("the business tab has every part of revenue", async () => {
  open("/companies/AAA/business");
  const row = (await screen.findByText("Europe")).closest("tr") as HTMLElement;
  for (const text of ["$20.0B", "$25.0B", "+25.0%", "25%"]) expect(within(row).getByText(text)).toBeTruthy();
});

test("the filings tab marks words that changed and shows more on request", async () => {
  open("/companies/AAA/filings");
  expect((await screen.findByText("Europe")).tagName).toBe("DEL");
  expect(screen.getByText("Asia").tagName).toBe("INS");
  expect(screen.queryByText("five")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show all 6 changes" }));
  expect(screen.getByText("five")).toBeTruthy();
  expect(screen.getByText("⚠ Flagged")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Download fund holdings" })).toBeTruthy();
});

test("a missing earlier report isn't shown as a purchase", async () => {
  const holding = { manager: "Late", shares: 5e6, before: null, change: null, part: 0.005 };
  const ownership = {
    quarter: "2026-06-30",
    previous: "2026-03-31",
    managers: 2,
    part: 0.6,
    growth: 0.02,
    new: 0,
    gone: 1,
    largest: [holding, { ...holding, manager: "Steady", before: 5e6, change: 0 }],
    buyers: [],
    sellers: [{ ...holding, manager: "Seller", shares: 0, before: 3e6, change: -3e6 }],
  };
  open("/companies/AAA/filings", { ...COMPANY, filings: { ...COMPANY.filings, ownership } });
  const cell = async (name: string) => (await screen.findByText(name)).closest("tr")?.cells[2]?.textContent;
  expect(await cell("Late")).toBe("No earlier report");
  expect(await cell("Steady")).toBe("0");
  expect(await cell("Seller")).toBe("Sold all");
});

test("a thesis is saved, and isn't lost by looking at another tab", async () => {
  const fetch = open("/companies/AAA/thesis", COMPANY, (url, body) =>
    url.endsWith("/notes") ? { ...(body as object), updated: "2026-12-02T10:00:00+00:00" } : undefined,
  );
  fireEvent.change(await screen.findByLabelText("Thesis"), { target: { value: "Too cheap" } });
  fireEvent.click(screen.getByRole("link", { name: "Business" }));
  fireEvent.click(screen.getByRole("link", { name: "Thesis" }));
  expect((screen.getByLabelText("Thesis") as HTMLTextAreaElement).value).toBe("Too cheap");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Saved 2 Dec 2026")).toBeTruthy();
  expect(posted(fetch, "/api/companies/AAA/notes")[0].thesis).toBe("Too cheap");
});

test("long unchanged text is shortened around the changes", () => {
  const text = Array.from({ length: 100 }, (_, i) => `w${i}`).join(" ");
  expect(shorten(text, false, false)).toMatch(/^w0 .* w17 … w82 .* w99$/);
  expect(shorten(text, true, false)).toMatch(/^… w82 /);
  expect(shorten("a short text", false, false)).toBe("a short text");
});
