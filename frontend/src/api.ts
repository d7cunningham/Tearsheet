export interface Health {
  status: "ok" | "degraded";
  version: string;
  storage_writable: boolean;
}

/** A line in the list of results. Both Sharpe checks only exist for validations. */
export interface Result {
  id: string;
  kind: "backtest" | "validation" | "holdout";
  name: string;
  /** The same for results that came from the same logic and settings. */
  version: string;
  created: string;
  start: string;
  end: string;
  annual_return: number;
  sharpe: number | null;
  max_drawdown: number;
  /** Whether an ordinary backtest from before the holdout existed ran into it. */
  saw_holdout: boolean;
  walk_forward_sharpe?: number | null;
  deflated_probability?: number | null;
}

export interface Metrics {
  total_return: number;
  annual_return: number;
  volatility: number;
  sharpe: number | null;
  sortino: number | null;
  max_drawdown: { depth: number; peak: string; trough: string; recovered: string | null };
  calmar: number | null;
}

export interface Estimate {
  name: string;
  value: number;
  standard_error: number;
  t_stat: number;
}

export interface Attribution {
  alpha: Estimate;
  loadings: Estimate[];
  r_squared: number;
  days: number;
  start: string;
  end: string;
}

export interface Year {
  year: number;
  months: (number | null)[];
  total: number;
  benchmark: number | null;
}

export interface Trade {
  date: string;
  ticker: string;
  shares: number;
  price: number;
  commission: number;
  cost: number;
  reason: string;
}

export interface Report {
  schema: number;
  name: string;
  created: string;
  start: string;
  end: string;
  source: string;
  universe: string[];
  settings: {
    initial_cash: number;
    fill_at: "open" | "close";
    delay: number;
    max_leverage: number;
    costs: { spread_bps: number; slippage_bps: number };
  };
  warnings: string[];
  open_orders: Record<string, string>;
  metrics: Metrics;
  activity: {
    trades: number;
    turnover: number;
    costs: number;
    financing: number;
    exposure: number;
    closed_positions: number;
    win_rate: number | null;
  };
  series: {
    dates: string[];
    equity: number[];
    drawdown: number[];
    benchmark?: number[];
    benchmark_drawdown?: number[];
  };
  years: Year[];
  contributions: { ticker: string; profit: number; held: number; weight: number }[];
  recent_trades: Trade[];
  benchmark: {
    ticker: string;
    metrics: Metrics;
    beta: number | null;
    correlation: number | null;
  } | null;
  attribution: Attribution | null;
}

export interface StrategyEntry {
  name: string;
  summary: string;
  modified: string;
  version: string;
}

export interface StrategyFile {
  name: string;
  source: string;
  version: string;
}

export type Parameters = Record<string, number | string | boolean>;

export interface RunRequest {
  kind: "backtest" | "validation" | "holdout";
  source: string;
  settings?: unknown;
  start?: string | null;
  end?: string | null;
  benchmark?: string;
  train_months?: number;
  test_months?: number;
}

export interface Job {
  id: string;
  kind: string;
  state: "queued" | "running" | "done" | "failed" | "cancelled";
  progress: string;
  result: {
    report_id?: string;
    validation_id?: string;
    forward_id?: string;
    ticker?: string;
    logs?: string;
    seconds?: number;
    updates?: DataUpdate[];
  };
  error: string | null;
  error_line: number | null;
  missing_tickers: string[];
}

export interface DataUpdate {
  ticker: string;
  kind: string;
  ok: boolean;
  message: string;
}

export interface DataList {
  sec_contact_set: boolean;
  tickers: { ticker: string; first: string; last: string; days: number; financials: boolean }[];
}

export interface Holdout {
  start: string;
  uses: { time: string; strategy: string; code: string }[];
}

export interface Fold {
  train_start: string;
  train_end: string;
  test_start: string;
  test_end: string;
  parameters: Parameters;
  train_sharpe: number | null;
  test_sharpe: number | null;
  test_return: number;
}

export interface Validation {
  name: string;
  start: string;
  end: string;
  holdout_start: string;
  source: string;
  settings: Report["settings"];
  walk: { train_months: number; test_months: number };
  warnings: string[];
  benchmark: { ticker: string; metrics: Metrics } | null;
  metrics: Metrics;
  variants: { parameters: Parameters; metrics: Metrics }[];
  walk_forward: {
    metrics: Metrics;
    default_metrics: Metrics;
    benchmark_metrics: Metrics | null;
    folds: Fold[];
    series: { dates: string[]; equity: number[]; benchmark?: number[] };
  } | null;
  /** Lists of five hold the 5th, 25th, 50th, 75th and 95th percentile. */
  bootstrap: {
    paths: number;
    block_days: number;
    annual_return: number[];
    sharpe: number[];
    max_drawdown: number[];
    chance_of_loss: number;
    chance_of_beating_benchmark: number | null;
    series: { dates: string[]; actual: number[]; low: number[]; middle: number[]; high: number[] };
  };
  deflated: { sharpe: number; threshold: number; probability: number; trials: number } | null;
}

/** Fields other than the first three are missing if the record was altered. */
export interface ForwardSummary {
  id: string;
  status: "running" | "stopped" | "altered";
  problem: string | null;
  name?: string;
  version?: string;
  started?: string;
  last_day?: string | null;
  days?: number;
  equity?: number;
  total_return?: number;
}

export interface ForwardList {
  tests: ForwardSummary[];
  deleted: { time: string; id: string; strategy: string }[];
}

export interface ForwardTest extends Required<ForwardSummary> {
  source: string;
  code: string;
  /** The hash of the latest log entry, which covers everything before it. */
  head: string;
  entries: number;
  first_day: string;
  expected: {
    start: string;
    end: string;
    annual_return: number;
    volatility: number;
    sharpe: number | null;
    max_drawdown: number;
    low: number[];
    middle: number[];
    high: number[];
  };
  report: Report | null;
  late: number;
  waiting: Record<string, string>;
  decisions: {
    day: string;
    logged: string;
    late: boolean;
    equity: number;
    orders: Record<string, string>;
    hash: string;
  }[];
}

export interface PortfolioSummary {
  id: string;
  name: string;
  created: string;
  as_of: string;
  equity: number;
  total_return: number;
  positions: number;
}

export interface PaperPortfolio extends PortfolioSummary {
  initial_cash: number;
  benchmark: string;
  cash: number;
  holdings: {
    ticker: string;
    shares: number;
    price: number;
    value: number;
    weight: number;
    profit: number | null;
  }[];
  trades: {
    id: string;
    ticker: string;
    shares: number;
    entered: string;
    backdated: boolean;
    filled: string | null;
    /** The part that was filled. Less than 1 if the price rose overnight and the cash ran out. */
    part: number;
    price: number | null;
  }[];
  report: Report | null;
}

export interface CompanySummary {
  ticker: string;
  name: string;
  sector: string;
  created: string;
  price: number;
  price_date: string;
  market_cap: number;
  pe: number | null;
  return_year: number;
  /** Value per share in the base case of the cash flow model, if the company has one. */
  value: number | null;
  flags: number;
}

export interface Multiples {
  market_cap: number;
  enterprise_value: number;
  pe: number | null;
  ev_ebitda: number | null;
  ps: number | null;
  pb: number | null;
  fcf_yield: number | null;
  growth: number | null;
  operating_margin: number | null;
}

/** Everything is a fraction. The last three are of revenue. */
export interface Assumptions {
  growth: number;
  terminal_growth: number;
  margin: number;
  tax_rate: number;
  wacc: number;
  capex: number;
  depreciation: number;
  working_capital: number;
}

export interface ForecastYear {
  revenue: number;
  operating_income: number;
  tax: number;
  depreciation: number;
  capex: number;
  working_capital: number;
  free_cash_flow: number;
  present_value: number;
}

/** What changes with the assumptions. */
export interface ModelResult {
  assumptions: Assumptions;
  result: {
    years: ForecastYear[];
    terminal_value: number;
    enterprise_value: number;
    equity_value: number;
    per_share: number;
    terminal_share: number | null;
  };
  /** Rows are discount rates and columns are long-run growth rates. */
  sensitivity: { rates: number[]; growths: number[]; values: (number | null)[][] };
  implied_growth: number | null;
}

export interface CashFlowModel extends ModelResult {
  reason: null;
  capital: {
    risk_free: number;
    beta: number;
    equity_premium: number;
    cost_of_equity: number;
    cost_of_debt: number;
    equity_weight: number;
    wacc: number;
  };
  start: { revenue: number; margin: number; net_claims: number; shares: number };
  scenarios: { name: "bear" | "base" | "bull"; assumptions: Assumptions; per_share: number }[];
}

export type PeerRow = Multiples & { ticker: string; name: string };

export interface FiscalYear {
  end: string;
  revenue: number | null;
  gross_margin: number | null;
  operating_income: number | null;
  operating_margin: number | null;
  net_income: number | null;
  net_margin: number | null;
  operating_cash_flow: number | null;
  free_cash_flow: number | null;
  cash_conversion: number | null;
  return_on_equity: number | null;
  capex: number | null;
  research: number | null;
  dividends: number | null;
  buybacks: number | null;
  acquisitions: number | null;
}

export interface TextChange {
  kind: "added" | "removed" | "reworded";
  pieces: { kind: "same" | "added" | "removed"; text: string }[];
  words: number;
}

export interface TextComparison {
  form: string;
  filed: string;
  period: string;
  previous_filed: string;
  link: string;
  previous_link: string;
  sections: {
    name: string;
    similarity: number;
    words: number;
    words_before: number;
    words_added: number;
    words_removed: number;
    total_changes: number;
    /** The largest ones only. */
    changes: TextChange[];
  }[];
  /** Sections that only one of the two reports has in full. */
  skipped: string[];
}

export interface TradeTotal {
  people: number;
  trades: number;
  value: number;
  planned_value: number;
}

export interface FundHolding {
  manager: string;
  shares: number;
  /** Null if the manager filed no report at all for the quarter before. */
  before: number | null;
  change: number | null;
  part: number;
}

export interface CompanyNotes {
  thesis: string;
  catalysts: string;
  risks: string;
  assumptions: Assumptions | null;
  updated: string | null;
}

export interface Company {
  ticker: string;
  name: string;
  created: string;
  peers_chosen: boolean;
  warnings: string[];
  notes: CompanyNotes;
  snapshot: {
    price: number;
    price_date: string;
    sector: string;
    industry: string;
    exchange: string;
    shares: number;
    low: number;
    high: number;
    return_year: number;
    market_return_year: number;
    dividend_yield: number;
    period_end: string;
    multiples: Multiples;
    debt: number;
    cash: number;
  };
  prices: { dates: string[]; company: number[]; market: number[] };
  valuation: CashFlowModel | { reason: string };
  comps: {
    used: ("pe" | "ev_ebitda" | "ps" | "pb")[];
    rows: PeerRow[];
    own: PeerRow;
    median: Record<"pe" | "ev_ebitda" | "ps" | "pb" | "growth" | "operating_margin", number | null>;
    implied: { multiple: string; peers: number; median: number; low: number; price: number; high: number }[];
  };
  business: {
    latest: FiscalYear;
    years: FiscalYear[];
    breakdowns: {
      axis: "segment" | "product" | "region";
      years: string[];
      totals: number[];
      rows: { name: string; values: (number | null)[] }[];
    }[];
  };
  filings: {
    texts: TextComparison[];
    insiders: {
      since: string;
      filings: number;
      bought: TradeTotal;
      sold: TradeTotal;
      trades: {
        day: string;
        owner: string;
        role: string;
        shares: number;
        price: number | null;
        value: number | null;
        planned: boolean;
        link: string;
      }[];
    };
    ownership: {
      quarter: string;
      previous: string;
      managers: number;
      part: number;
      /** Change in shares held by managers that reported for both quarters. */
      growth: number | null;
      new: number;
      gone: number;
      largest: FundHolding[];
      buyers: FundHolding[];
      sellers: FundHolding[];
    } | null;
    events: { filed: string; events: string[]; link: string }[];
    quality: { name: string; status: "flag" | "ok" | "unknown"; detail: string }[];
  };
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, options: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  if (!response.ok) throw new ApiError(response.status, await explain(path, response));
  // Deleting returns nothing.
  return (response.status === 204 ? undefined : await response.json()) as T;
}

async function explain(path: string, response: Response): Promise<string> {
  try {
    const { detail } = (await response.json()) as { detail: unknown };
    if (typeof detail === "string") return detail;
    // A rejected form field.
    if (Array.isArray(detail)) {
      return detail.map((item: { loc: string[]; msg: string }) => `${item.loc.at(-1)}: ${item.msg}`).join(". ");
    }
  } catch {
    // Not JSON, such as a gateway error page.
  }
  return `${path} failed (${response.status})`;
}

const get = <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal });

const send = <T>(method: string, path: string, body?: unknown) =>
  request<T>(path, {
    method,
    // The backend requires the second header, which other websites can't send.
    headers: { "Content-Type": "application/json", "X-Tearsheet": "1" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

const id = encodeURIComponent;

export const isNotFound = (error: unknown) => error instanceof ApiError && error.status === 404;

/** The backend refuses with this status when a ticker hasn't been downloaded yet. */
export const isNotDownloaded = (error: unknown) => error instanceof ApiError && error.status === 424;

export const explainError = (error: unknown) =>
  error instanceof TypeError ? "Can't reach the backend. Check that it is running." : (error as Error).message;

export const fetchHealth = (signal?: AbortSignal) => get<Health>("/api/health", signal);

/** Newest first. */
export const fetchResults = (signal?: AbortSignal) => get<Result[]>("/api/results", signal);

export const fetchReport = (report: string, signal?: AbortSignal) =>
  get<Report>(`/api/reports/${id(report)}`, signal);

export const tradesUrl = (report: string) => `/api/reports/${id(report)}/trades.csv`;

export const fetchValidation = (report: string, signal?: AbortSignal) =>
  get<Validation>(`/api/validations/${id(report)}`, signal);

export const deleteReport = (report: string) => send<void>("DELETE", `/api/reports/${id(report)}`);

export const deleteValidation = (report: string) =>
  send<void>("DELETE", `/api/validations/${id(report)}`);

export const fetchHoldout = (signal?: AbortSignal) => get<Holdout>("/api/holdout", signal);

export const fetchStrategies = (signal?: AbortSignal) =>
  get<StrategyEntry[]>("/api/strategies", signal);

export const fetchStrategy = (name: string, signal?: AbortSignal) =>
  get<StrategyFile>(`/api/strategies/${id(name)}`, signal);

/** `basedOn` is the version being replaced, or null to create the file. */
export const saveStrategy = (name: string, source: string, basedOn: string | null) =>
  send<StrategyFile>("PUT", `/api/strategies/${id(name)}`, { source, based_on: basedOn });

/** Refused if the file has changed since `version`. */
export const deleteStrategy = (name: string, version: string) =>
  send<void>("DELETE", `/api/strategies/${id(name)}?version=${id(version)}`);

export const startRun = (run: RunRequest) => send<Job>("POST", "/api/runs", run);

export const fetchJob = (job: string) => get<Job>(`/api/runs/${id(job)}`);

export const cancelJob = (job: string) => send<Job>("DELETE", `/api/runs/${id(job)}`);

export const fetchData = (signal?: AbortSignal) => get<DataList>("/api/data", signal);

export const startDownload = (tickers: string[]) => send<Job>("POST", "/api/data", { tickers });

/** Newest first. */
export const fetchForwardTests = (signal?: AbortSignal) => get<ForwardList>("/api/forward", signal);

export const fetchForwardTest = (test: string, signal?: AbortSignal) =>
  get<ForwardTest | ForwardSummary>(`/api/forward/${id(test)}`, signal);

/** Freezes the code and settings of a saved report. */
export const startForwardTest = (kind: "backtest" | "validation", report: string) =>
  send<Job>("POST", "/api/forward", { kind, report_id: report });

export const updateForwardTests = () => send<Job>("POST", "/api/forward/update");

export const stopForwardTest = (test: string) => send<ForwardSummary>("POST", `/api/forward/${id(test)}/stop`);

export const deleteForwardTest = (test: string) => send<void>("DELETE", `/api/forward/${id(test)}`);

/** Newest first. */
export const fetchPortfolios = (signal?: AbortSignal) => get<PortfolioSummary[]>("/api/portfolios", signal);

export const fetchPortfolio = (portfolio: string, signal?: AbortSignal) =>
  get<PaperPortfolio>(`/api/portfolios/${id(portfolio)}`, signal);

export const createPortfolio = (name: string, cash: number) =>
  send<{ id: string }>("POST", "/api/portfolios", { name, cash });

export const deletePortfolio = (portfolio: string) => send<void>("DELETE", `/api/portfolios/${id(portfolio)}`);

/** Negative shares sell. Without a day, the trade fills at the next market open. */
export const addTrade = (portfolio: string, ticker: string, shares: number, day: string | null) =>
  send<PaperPortfolio>("POST", `/api/portfolios/${id(portfolio)}/trades`, { ticker, shares, day });

export const removeTrade = (portfolio: string, trade: string) =>
  send<PaperPortfolio>("DELETE", `/api/portfolios/${id(portfolio)}/trades/${id(trade)}`);

export const fetchCompanies = (signal?: AbortSignal) => get<CompanySummary[]>("/api/companies", signal);

export const fetchCompany = (ticker: string, signal?: AbortSignal) =>
  get<Company>(`/api/companies/${id(ticker)}`, signal);

/** Empty `peers` are chosen automatically. Without them, the current choice stays. */
export const buildCompany = (ticker: string, options: { peers?: string[]; holdings?: boolean } = {}) =>
  send<Job>("POST", "/api/companies", { ticker, ...options });

export const deleteCompany = (ticker: string) => send<void>("DELETE", `/api/companies/${id(ticker)}`);

export const valueCompany = (ticker: string, assumptions: Assumptions) =>
  send<ModelResult>("POST", `/api/companies/${id(ticker)}/valuation`, assumptions);

export const saveNotes = (ticker: string, notes: Omit<CompanyNotes, "updated">) =>
  send<CompanyNotes>("PUT", `/api/companies/${id(ticker)}/notes`, notes);
