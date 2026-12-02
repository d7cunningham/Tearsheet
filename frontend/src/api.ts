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
