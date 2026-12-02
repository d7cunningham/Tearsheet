export interface Health {
  status: "ok" | "degraded";
  version: string;
  storage_writable: boolean;
}

export interface ReportSummary {
  id: string;
  name: string;
  created: string;
  start: string;
  end: string;
  total_return: number;
  annual_return: number;
  sharpe: number | null;
  max_drawdown: number;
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

export class NotFoundError extends Error {}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal });
  if (response.status === 404) throw new NotFoundError(path);
  if (!response.ok) throw new Error(`${path} failed (${response.status})`);
  return (await response.json()) as T;
}

export const fetchHealth = (signal?: AbortSignal) => get<Health>("/api/health", signal);

export const fetchReports = (signal?: AbortSignal) => get<ReportSummary[]>("/api/reports", signal);

export const fetchReport = (id: string, signal?: AbortSignal) =>
  get<Report>(`/api/reports/${encodeURIComponent(id)}`, signal);

export const tradesUrl = (id: string) => `/api/reports/${encodeURIComponent(id)}/trades.csv`;
