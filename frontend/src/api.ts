export interface Health {
  status: "ok" | "degraded";
  version: string;
  storage_writable: boolean;
}

/** A listed company. `sure` is false if its name is only similar to what was typed. */
export interface Listing {
  ticker: string;
  name: string;
  sure: boolean;
}

/** A line in the list of saved backtests. */
export interface Result {
  id: string;
  name: string;
  /** The same for results that came from the same logic and settings. */
  version: string;
  created: string;
  start: string;
  end: string;
  annual_return: number;
  sharpe: number | null;
  max_drawdown: number;
  /** Whether a backtest from before the out-of-sample period existed ran into it. */
  saw_holdout: boolean;
  /** These are missing if the checks haven't run. */
  walk_forward_sharpe?: number | null;
  out_of_sample_sharpe?: number | null;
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
    /** Missing in results from before cash could earn interest. */
    cash_interest?: boolean;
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
    /** Missing in reports from before cash earned interest. */
    interest?: number;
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
  /** The same tickers in equal parts. Missing with a single ticker and in older reports. */
  equal_weight?: Metrics | null;
  attribution: Attribution | null;
  /** Missing in portfolios, and in backtests from before every one was checked. */
  robustness?: Robustness | { reason: string };
  /** Missing until the test has been run. */
  out_of_sample?: OutOfSample;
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

/** Checks on whether a backtest is likely to be real. */
export interface Robustness {
  reason: null;
  walk: { train_months: number; test_months: number };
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
  /** Confidence that the true Sharpe ratio is above zero, and above the benchmark's. Null if the
   * strategy never traded. This and the costs are missing in older reports. */
  probabilistic?: {
    sharpe: number;
    probability: number;
    benchmark_sharpe: number | null;
    benchmark_probability: number | null;
    versions: number;
  } | null;
  /** The same strategy if each trade cost this much. */
  costs?: { cost_bps: number; metrics: Metrics }[];
}

/** The same strategy on the final period, which no backtest sees. */
export interface OutOfSample {
  created: string;
  start: string;
  end: string;
  metrics: Metrics;
  benchmark: Report["benchmark"];
  series: Report["series"];
  warnings: string[];
  /** How often this strategy had been tested there by then, whatever its version. */
  looks: number;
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
  /** These are null in reports from before the rating, and if there can't be one. */
  score: number | null;
  rating: RatingName | null;
  target: number | null;
  upside: number | null;
}

export type RatingName = "Outperform" | "Peer Perform" | "Underperform";

/** Percentiles and scores run from 0 to 100. Higher is always the better side. */
export interface Rating {
  reason: null;
  rating: RatingName;
  score: number;
  /** Why the score alone would give another rating than the target allows. */
  held_back: string | null;
  /** In twelve months. */
  target: number;
  fair_value: number;
  low: number;
  high: number;
  /** Whether the estimates are too far apart for the target to say much. */
  wide: boolean;
  upside: number;
  /** With dividends. */
  expected_return: number;
  cost_of_equity: number;
  methods: { name: string; detail: string; weight: number; value: number }[];
  peers: number;
  components: {
    name: string;
    label: string;
    description: string;
    /** Zero if the component has no score, as its usual weight then goes to the others. */
    weight: number;
    usual_weight: number;
    score: number | null;
  }[];
  measures: {
    name: string;
    component: string;
    label: string;
    better: "high" | "low";
    format: "percent" | "points" | "times" | "number";
    description: string;
    value: number | null;
    median: number | null;
    percentile: number | null;
  }[];
  strengths: string[];
  weaknesses: string[];
}

/** What analysts and other investors think. */
export interface Street {
  fetched: string;
  analysts: number;
  /** From 1, strong buy, to 5, strong sell. */
  rating: number | null;
  target: number | null;
  target_low: number | null;
  target_high: number | null;
  upside: number | null;
  /** Targets by named firms in the last 90 days. */
  recent_targets: number;
  recent_target: number | null;
  eps_revised_from: number | null;
  eps_revised_to: number | null;
  counts: { months_ago: number; buy: number; hold: number; sell: number }[];
  actions: {
    day: string;
    firm: string;
    action: "Upgrade" | "Downgrade" | "New coverage" | "Unchanged";
    rating: string | null;
    rating_before: string | null;
    target: number | null;
    target_before: number | null;
  }[];
  estimates: {
    period: string;
    eps: number | null;
    eps_low: number | null;
    eps_high: number | null;
    eps_growth: number | null;
    revenue: number | null;
    revenue_growth: number | null;
    analysts: number | null;
  }[];
  surprises: { quarter: string; actual: number; estimate: number | null; surprise: number | null }[];
  next_earnings: string | null;
  short_share: number | null;
  short_days: number | null;
  short_change: number | null;
  reddit: { mentions: number; before: number; rank: number | null } | null;
}

export type Stance = "very negative" | "negative" | "neutral" | "positive" | "very positive";

/** `items` are the numbers of the headlines that a point rests on. */
export interface NewsPoint {
  text: string;
  items: number[];
}

/** What the AI made of recent headlines. */
export interface Sentiment {
  reason: null;
  score: number;
  positive: number;
  neutral: number;
  negative: number;
  summary: string;
  positives: NewsPoint[];
  concerns: NewsPoint[];
  items: { number: number; title: string; source: string; day: string; link: string; stance: Stance }[];
  /** How many headlines it was given. */
  read: number;
  model: string;
  created: string;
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

/** Everything is a fraction, except for the exit multiple. */
export interface Assumptions {
  first_growth: number;
  second_growth: number;
  /** In years three to five. */
  growth: number;
  terminal_growth: number;
  margin: number;
  tax_rate: number;
  wacc: number;
  capex: number;
  depreciation: number;
  working_capital: number;
  exit_multiple: number;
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
    /** The average of the two after it, as of today. */
    terminal_value: number;
    by_growth: number;
    by_multiple: number | null;
    implied_multiple: number | null;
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
  /** Whether growth is from analysts, and the median multiple of similar companies if there is one. */
  sources: { growth: boolean; multiple: number | null };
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

/** Sentences that Claude wrote and that agree with the report. */
export interface Explanation {
  reason: null;
  rating: string[];
  valuation: string[];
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
  /** These are null in reports made before they existed. `street` is also null without any data. */
  rating: Rating | { reason: string } | null;
  street: Street | null;
  sentiment: Sentiment | { reason: string } | null;
  /** Null without a key for Claude, without a rating, and in reports from before it existed. */
  explanation: Explanation | { reason: string } | null;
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

export const explainError = (error: unknown) =>
  error instanceof TypeError ? "Can't reach the backend. Check that it is running." : (error as Error).message;

export const fetchHealth = (signal?: AbortSignal) => get<Health>("/api/health", signal);

/** Newest first. */
export const fetchResults = (signal?: AbortSignal) => get<Result[]>("/api/results", signal);

export const fetchReport = (report: string, signal?: AbortSignal) =>
  get<Report>(`/api/reports/${id(report)}`, signal);

export const tradesUrl = (report: string) => `/api/reports/${id(report)}/trades.csv`;

export const deleteReport = (report: string) => send<void>("DELETE", `/api/reports/${id(report)}`);

/** Every run on the final period is recorded for good. */
export const startOutOfSample = (report: string) => send<Job>("POST", `/api/reports/${id(report)}/out-of-sample`);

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

/** The report as an Excel workbook. */
export const workbookLink = (ticker: string) => `/api/companies/${encodeURIComponent(ticker)}/workbook`;

export const startDownload = (tickers: string[]) => send<Job>("POST", "/api/data", { tickers });

/** Newest first. */
export const fetchForwardTests = (signal?: AbortSignal) => get<ForwardList>("/api/forward", signal);

export const fetchForwardTest = (test: string, signal?: AbortSignal) =>
  get<ForwardTest | ForwardSummary>(`/api/forward/${id(test)}`, signal);

/** Freezes the code and settings of a saved backtest. */
export const startForwardTest = (report: string) => send<Job>("POST", "/api/forward", { report_id: report });

export const updateForwardTests = () => send<Job>("POST", "/api/forward/update");

export const stopForwardTest = (test: string) => send<ForwardSummary>("POST", `/api/forward/${id(test)}/stop`);

export const deleteForwardTest = (test: string) => send<void>("DELETE", `/api/forward/${id(test)}`);

export const fetchCompanies = (signal?: AbortSignal) => get<CompanySummary[]>("/api/companies", signal);

/** Companies whose name or ticker fits what was typed, likeliest first. */
export const searchCompanies = (text: string, signal?: AbortSignal) =>
  get<Listing[]>(`/api/companies/search?q=${encodeURIComponent(text)}`, signal);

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
