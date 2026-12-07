import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Assumptions, CashFlowModel, Company, FiscalYear, PeerRow, Rating, Sentiment, Street } from "../api";
import { CompanyPage } from "./CompanyPage";
import { shorten } from "./Filings";
import { ResearchPage } from "./ResearchPage";
import { ratingWord } from "./Street";

vi.mock("../report/TimeChart", () => ({ TimeChart: (props: { label: string }) => <div>{props.label}</div> }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE: Assumptions = {
  first_growth: 0.1,
  second_growth: 0.09,
  growth: 0.077,
  terminal_growth: 0.025,
  margin: 0.3,
  tax_rate: 0.16,
  wacc: 0.0984,
  capex: 0.02,
  depreciation: 0.02,
  working_capital: -0.05,
  exit_multiple: 14,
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
  sources: { growth: true, multiple: 18 },
  assumptions: BASE,
  result: {
    years: [],
    terminal_value: 90e9,
    by_growth: 80e9,
    by_multiple: 100e9,
    implied_multiple: 11,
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

const RATING: Rating = {
  reason: null,
  rating: "Outperform",
  score: 64.4,
  held_back: null,
  target: 236,
  fair_value: 255,
  low: 180,
  high: 300,
  wide: false,
  upside: 0.18,
  expected_return: 0.19,
  cost_of_equity: 0.1,
  methods: [
    { name: "Its usual 5-year P/E", detail: "P/E moves from 20x to 25x", weight: 0.54, value: 300 },
    { name: "Cash flow model", detail: "Base case", weight: 0.46, value: 180 },
  ],
  peers: 10,
  components: [
    { name: "valuation", label: "Valuation", description: "Return", weight: 0.5, usual_weight: 0.45, score: 68 },
    { name: "health", label: "Financial health", description: "Debt", weight: 0.5, usual_weight: 0.45, score: 60.8 },
    { name: "news", label: "News sentiment", description: "Headlines", weight: 0, usual_weight: 0.1, score: null },
  ],
  measures: [
    {
      name: "debt_change",
      component: "health",
      label: "Change in debt to assets",
      better: "low",
      format: "points",
      description: "Against a year earlier",
      value: -0.053,
      median: 0.004,
      percentile: 90,
    },
  ],
  strengths: ["Debt fell by 5.3 points"],
  weaknesses: [],
};

const STREET: Street = {
  fetched: "2026-12-01T10:00:00+00:00",
  analysts: 20,
  rating: 1.8,
  target: 230,
  target_low: 150,
  target_high: 300,
  upside: 0.15,
  recent_targets: 2,
  recent_target: 240,
  eps_revised_from: 8,
  eps_revised_to: 8.5,
  counts: [{ months_ago: 0, buy: 12, hold: 7, sell: 1 }],
  actions: [
    {
      day: "2026-11-20",
      firm: "Example Bank",
      action: "Upgrade",
      rating: "Overweight",
      rating_before: "Neutral",
      target: 250,
      target_before: 210,
    },
  ],
  estimates: [
    {
      period: "Next year",
      eps: 8.5,
      eps_low: null,
      eps_high: null,
      eps_growth: 0.1,
      revenue: 110e9,
      revenue_growth: 0.1,
      analysts: 18,
    },
  ],
  surprises: [{ quarter: "2026-09-30", actual: 2.1, estimate: 2, surprise: 0.05 }],
  next_earnings: "2027-01-28",
  short_share: 0.02,
  short_days: 1.5,
  short_change: -0.1,
  reddit: { mentions: 12, before: 30, rank: 45 },
};

const SENTIMENT: Sentiment = {
  reason: null,
  score: 61.2,
  positive: 1,
  neutral: 0,
  negative: 0,
  summary: "Investors like the new product.",
  positives: [{ text: "Strong orders.", items: [3] }],
  concerns: [],
  items: [
    {
      number: 3,
      title: "Orders jump",
      source: "Wire",
      day: "2026-11-30",
      link: "https://news.example/3",
      stance: "very positive",
    },
  ],
  read: 40,
  model: "claude-test",
  created: "2026-12-01T10:00:00+00:00",
};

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
  rating: RATING,
  street: STREET,
  sentiment: SENTIMENT,
  explanation: { reason: null, rating: ["Growth helps.", "Debt is low."], valuation: [] },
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
        <Route path="/research" element={<ResearchPage />} />
        <Route path="/research/:ticker/:tab?" element={<CompanyPage />} />
      </Routes>
    </MemoryRouter>,
  );
  return fetch;
}

const posted = (fetch: ReturnType<typeof open>, url: string) =>
  fetch.mock.calls.filter(([called, options]) => called === url && options?.body).map(([, o]) => JSON.parse(o?.body as string));

const APPLES = [
  { ticker: "AAPL", name: "Apple Inc.", sure: true },
  { ticker: "APLE", name: "Apple Hospitality", sure: true },
];

/** Opens the list of reports, with a search that always finds the same companies, and types a name. */
function type(text: string, found: unknown) {
  const fetch = open("/research", COMPANY, (url) => (url.startsWith("/api/companies/search") ? found : undefined));
  const box = screen.getByRole("combobox");
  fireEvent.change(box, { target: { value: text } });
  return { fetch, box };
}

test("a report can be created from a company's name", async () => {
  const { fetch } = type("apple", APPLES);
  fireEvent.click(screen.getByRole("button", { name: "Create report" }));
  expect(await screen.findByRole("heading", { name: "Example Inc AAA" })).toBeTruthy();
  expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "AAPL" }]);
});

test("another suggestion can be chosen with the keyboard", async () => {
  const { fetch, box } = type("apple", APPLES);
  expect(await screen.findAllByRole("option")).toHaveLength(2);
  fireEvent.keyDown(box, { key: "ArrowDown" });
  expect(screen.getByRole("option", { selected: true }).textContent).toContain("Apple Hospitality");
  fireEvent.submit(screen.getByRole("search"));
  await waitFor(() => expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "APLE" }]));
});

test("clicking a suggestion fills it in and starts nothing yet", async () => {
  const { fetch, box } = type("apple", APPLES);
  fireEvent.click(await screen.findByRole("option", { name: /Hospitality/ }));
  expect((box as HTMLInputElement).value).toBe("APLE");
  expect(screen.queryByRole("option")).toBeNull();
  expect(posted(fetch, "/api/companies")).toEqual([]);
});

test("a guess at a misspelled name has to be confirmed", async () => {
  const { fetch } = type("aplle", [{ ...APPLES[0], sure: false }]);
  fireEvent.submit(screen.getByRole("search"));
  expect(await screen.findByRole("option", { name: /Apple Inc/ })).toBeTruthy();
  expect(posted(fetch, "/api/companies")).toEqual([]);
  fireEvent.submit(screen.getByRole("search"));
  await waitFor(() => expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "AAPL" }]));
});

test("a ticker still works when the search doesn't", async () => {
  const { fetch } = type("aaa", new Response(null, { status: 500 }));
  fireEvent.submit(screen.getByRole("search"));
  await waitFor(() => expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "aaa" }]));
});

test("a report can be deleted from the list", async () => {
  const row = { ticker: "AAA", name: "Example Inc", rating: null, target: null, created: "2026-12-01", price: 200 };
  const fetch = open("/research", COMPANY, (url) => {
    if (url === "/api/companies") return [row, { ...row, ticker: "BBB", name: "Other Inc" }];
    return new Response(null, { status: 204 });
  });
  fireEvent.click(await screen.findByRole("button", { name: "Delete report on AAA" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete report on AAA for good" }));
  await waitFor(() => expect(screen.queryByText("Example Inc")).toBeNull());
  expect(screen.getByText("Other Inc")).toBeTruthy();
  expect(fetch.mock.calls.at(-1)).toMatchObject(["/api/companies/AAA", { method: "DELETE" }]);
});

test("the report begins with the rating, the target and how the score adds up", async () => {
  open("/research/AAA");
  expect(await screen.findByText("Growth helps.")).toBeTruthy();
  expect(screen.getByText(/is rated Outperform, with a 12-month target of \$236, 18% above today's price/)).toBeTruthy();
  const added = screen.getByText("Adds").closest("table") as HTMLTableElement;
  expect([...added.rows].map((row) => row.cells[3]?.textContent)).toEqual(["Adds", "34.0", "30.4", "–", "64.4"]);
  expect(screen.getByText(/News sentiment couldn't be scored/)).toBeTruthy();
  expect(screen.getByText("Investors like the new product.")).toBeTruthy();
  for (const text of ["BBB is left out", "−5.0%"]) {
    expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  }
  // The written reasons replace the strengths, and the estimates of value are on the Valuation tab.
  expect(screen.queryByText("Strengths")).toBeNull();
  expect(screen.queryByText("Estimates of value")).toBeNull();
  expect(screen.getByText(/Flagged: inventory/)).toBeTruthy();
  expect(screen.getByText(/isn't investment advice/)).toBeTruthy();
});

test("a company that can't be rated says why", async () => {
  open("/research/AAA", { ...COMPANY, rating: { reason: "It has no target." }, sentiment: { reason: "Off." }, street: null });
  expect(await screen.findByText("It has no target.")).toBeTruthy();
  expect(screen.getByText("Off.")).toBeTruthy();
  expect(screen.queryByText("12-month target")).toBeNull();
});

test("the valuation tab explains the target", async () => {
  open("/research/AAA/valuation", { ...COMPANY, rating: { ...RATING, wide: true } });
  const fair = (await screen.findByText("Fair value", { selector: ".ranges-row div" })).closest(".ranges-row");
  expect(fair?.textContent).toContain("$255");
  const rows = [...document.querySelectorAll(".estimates .ranges-row:not(.heading)")];
  expect(rows.map((row) => row.querySelector("strong")?.textContent)).toEqual(["$300", "$180", "$255"]);
  // Each method says in plain words what it means, before its own figures.
  expect(screen.getByText(/what they have usually paid/)).toBeTruthy();
  // The target is halfway from where the price would be anyway ($200 grown by 10% less 1% of dividends) to fair value.
  expect(screen.getByText("If nothing changes", { selector: "span" }).parentElement?.textContent).toContain("$218");
  const sum = (_: string, element: Element | null) => element?.tagName === "P" && !!element.textContent?.includes("½");
  expect(screen.getByText(sum).textContent).toContain("$218 + ½ × ($255 − $218) = $236");
  expect(screen.getByText(/The estimates are far apart here/)).toBeTruthy();
  expect(screen.getByText(sum).textContent).toContain("less 1.0% paid as dividends");
  expect(screen.queryByText(/cash flow model is left out/)).toBeNull();
  cleanup();

  // A company without dividends, whose cash flow model came out below zero.
  const methods = RATING.methods.filter((method) => method.name !== "Cash flow model");
  open("/research/AAA/valuation", { ...COMPANY, snapshot: { ...COMPANY.snapshot, dividend_yield: 0 }, rating: { ...RATING, methods } });
  expect(await screen.findByText(/cash flow model is left out/)).toBeTruthy();
  expect(screen.getByText(sum).textContent).not.toContain("dividends");
});

test("the street tab shows analysts, and the filings tab the labelled headlines", async () => {
  open("/research/AAA/street");
  expect(await screen.findByText("Upgrade from Neutral")).toBeTruthy();
  for (const text of ["$230.00", "from $210", "$8.50", "Reddit mentions in the last day", "Latest of 2 firms"]) {
    expect(screen.getByText(text)).toBeTruthy();
  }
  expect(screen.queryByRole("heading", { name: "Headlines" })).toBeNull();
  fireEvent.click(screen.getByRole("link", { name: "Filings and sentiment" }));
  const link = await screen.findByRole("link", { name: "Orders jump" });
  expect(link.getAttribute("href")).toBe("https://news.example/3");
  expect(within(link.closest("tr") as HTMLElement).getByText("Very positive")).toBeTruthy();
  expect(screen.getByText("[3]")).toBeTruthy();
  expect(screen.getByText(/claude-test read 40 headlines/)).toBeTruthy();
});

test("the street tab copes with a company that nobody covers", async () => {
  const nobody: Street = { ...STREET, analysts: 0, target: null, counts: [], actions: [], estimates: [], surprises: [], reddit: null };
  open("/research/AAA/street", { ...COMPANY, street: nobody, sentiment: { reason: "No recent headlines were found." } });
  expect(await screen.findByText(/lists no analysts/)).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Filings and sentiment" }));
  expect(await screen.findByText("No recent headlines were found.")).toBeTruthy();
});

test("average ratings are put into words", () => {
  expect([1, 1.8, 2.6, 4, 5].map(ratingWord)).toEqual(["Strong buy", "Buy", "Hold", "Sell", "Strong sell"]);
});

test("changing an assumption asks for a new value, and it can be kept", async () => {
  const fetch = open("/research/AAA/valuation", COMPANY, (url, body) => {
    if (url.endsWith("/valuation")) return { ...MODEL, result: { ...MODEL.result, per_share: 321 } };
    if (url.endsWith("/notes")) return { ...(body as object), updated: "2026-12-02T10:00:00+00:00" };
  });
  expect(await screen.findByText("$170.00")).toBeTruthy();
  expect(screen.getByText("Plus net cash")).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/Growth, years 3 to 5/), { target: { value: "12.5" } });
  fireEvent.change(screen.getByLabelText(/Exit multiple, ×/), { target: { value: "15" } });
  expect(await screen.findByText("$321.00")).toBeTruthy();
  expect(posted(fetch, "/api/companies/AAA/valuation")).toEqual([{ ...BASE, growth: 0.125, exit_multiple: 15 }]);

  fireEvent.click(screen.getByRole("button", { name: "Save as my case" }));
  expect(await screen.findByRole("button", { name: "Saved as my case" })).toBeTruthy();
  expect(posted(fetch, "/api/companies/AAA/notes")[0].assumptions.growth).toBe(0.125);
  fireEvent.click(screen.getByRole("button", { name: "Base" }));
  expect(await screen.findByText("$170.00")).toBeTruthy();
});

test("the report can be exported", async () => {
  open("/research/AAA");
  const link = await screen.findByRole("link", { name: "Export to Excel" });
  expect(link.getAttribute("href")).toBe("/api/companies/AAA/workbook");
});

test("impossible assumptions are explained and can't be kept", async () => {
  open("/research/AAA/valuation", COMPANY, (url) =>
    url.endsWith("/valuation") ? Response.json({ detail: "The discount rate must be higher" }, { status: 400 }) : undefined,
  );
  fireEvent.change(await screen.findByLabelText(/Discount rate/), { target: { value: "1" } });
  expect((await screen.findByRole("alert")).textContent).toBe("The discount rate must be higher");
  expect(screen.getByRole("button", { name: "Save as my case" }).hasAttribute("disabled")).toBe(true);
  fireEvent.change(screen.getByLabelText(/Discount rate/), { target: { value: "" } });
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Every assumption needs a number."));
});

test("other companies can be compared", async () => {
  const fetch = open("/research/AAA/valuation");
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
  open("/research/AAA/valuation", { ...COMPANY, valuation: { reason: "Not used for banks." } });
  expect(await screen.findByText("Not used for banks.")).toBeTruthy();
  expect(screen.queryByLabelText(/Growth/)).toBeNull();
});

test("the financials tab has every part of revenue", async () => {
  open("/research/AAA/financials");
  const row = (await screen.findByText("Europe")).closest("tr") as HTMLElement;
  for (const text of ["$20.0B", "$25.0B", "+25.0%", "25%"]) expect(within(row).getByText(text)).toBeTruthy();
});

test("the filings tab marks words that changed and shows more on request", async () => {
  open("/research/AAA/filings");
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
  open("/research/AAA/filings", { ...COMPANY, filings: { ...COMPANY.filings, ownership } });
  const cell = async (name: string) => (await screen.findByText(name)).closest("tr")?.cells[2]?.textContent;
  expect(await cell("Late")).toBe("No earlier report");
  expect(await cell("Steady")).toBe("0");
  expect(await cell("Seller")).toBe("Sold all");
});

test("long unchanged text is shortened around the changes", () => {
  const text = Array.from({ length: 100 }, (_, i) => `w${i}`).join(" ");
  expect(shorten(text, false, false)).toMatch(/^w0 .* w17 … w82 .* w99$/);
  expect(shorten(text, true, false)).toMatch(/^… w82 /);
  expect(shorten("a short text", false, false)).toBe("a short text");
});

test("the financials tab compares with similar companies", async () => {
  open("/research/AAA/financials");
  const row = (await screen.findByText("−5.3 pts")).closest("tr") as HTMLTableRowElement;
  expect([...row.cells].slice(1).map((cell) => cell.textContent)).toEqual(["−5.3 pts", "0.4 pts", "90"]);
});

test.each(["", "/street"])("a report from before the rating offers to refresh at %s", async (tab) => {
  const fetch = open(`/research/AAA${tab}`, { ...COMPANY, rating: null, street: null, sentiment: null });
  fireEvent.click(await screen.findByRole("button", { name: "Refresh the report" }));
  await waitFor(() => expect(posted(fetch, "/api/companies")).toEqual([{ ticker: "AAA" }]));
});

test("a company without a report can get one from its own address", async () => {
  let built = false;
  open("/research/AAA", COMPANY, (url, body) => {
    if (url === "/api/companies" && body) built = true;
    if (url === "/api/companies/AAA" && !built) return new Response(null, { status: 404 });
  });
  fireEvent.click(await screen.findByRole("button", { name: "Create report" }));
  expect(await screen.findByText("Rating components")).toBeTruthy();
});

test("a cash flow value below zero isn't an estimate of the share's value", async () => {
  const scenarios = MODEL.scenarios.map((one) => ({ ...one, per_share: -one.per_share }));
  open("/research/AAA/valuation", {
    ...COMPANY,
    valuation: { ...MODEL, scenarios, result: { ...MODEL.result, per_share: -170 } },
  });
  expect(await screen.findByText(/never earns enough/)).toBeTruthy();
  expect(screen.queryByText("Bear, base and bull case")).toBeNull();
});

test("the written reasons are shown", async () => {
  open("/research/AAA");
  expect(await screen.findByText("Growth helps.")).toBeTruthy();
  expect(screen.getByText("Debt is low.").closest("ul")?.className).toBe("reasons");
  expect(screen.queryByText("Reasons for the rating")).toBeNull();
});

test("a failure to write the reasons is mentioned", async () => {
  open("/research/AAA", { ...COMPANY, explanation: { reason: "The limit was reached." } });
  expect(await screen.findByText(/no written reasons. The limit was reached./)).toBeTruthy();
  // Without them, the measures that stand out take their place.
  expect(screen.getByText("Debt fell by 5.3 points")).toBeTruthy();
  expect(screen.queryByText("Weaknesses")).toBeNull();
});

test("analysts' targets show as a range, and an unrated company still gets its estimates of value", async () => {
  const analysts = { name: "Wall Street analysts", detail: "Average target of 20 analysts", weight: 0.15, value: 230 };
  open("/research/AAA/valuation", { ...COMPANY, rating: { ...RATING, methods: [...RATING.methods, analysts] } });
  expect((await screen.findByText("Wall Street analysts")).closest(".ranges-row")?.textContent).toContain("$150 to $300");
  cleanup();
  open("/research/AAA/valuation", { ...COMPANY, rating: { reason: "It has no target." } });
  expect((await screen.findByText("Wall Street targets")).parentElement?.textContent).toContain("$150 to $300");
  expect(screen.getAllByText("$100 to $280").length).toBeGreaterThan(0);
});
