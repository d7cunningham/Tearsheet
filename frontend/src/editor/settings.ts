import type { RunRequest } from "../api";

/** The run settings as typed. Text, so that a field can be empty while being edited. */
export interface RunForm {
  start: string;
  end: string;
  cash: string;
  benchmark: string;
  spread: string;
  slippage: string;
  leverage: string;
  fillAt: "open" | "close";
  trainYears: string;
  testYears: string;
}

export const DEFAULTS: RunForm = {
  start: "",
  end: "",
  cash: "100000",
  benchmark: "SPY",
  spread: "2",
  slippage: "1",
  leverage: "1",
  fillAt: "open",
  trainYears: "3",
  testYears: "1",
};

const KEY = "tearsheet.run";

export function loadForm(): RunForm {
  try {
    return { ...DEFAULTS, ...(JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<RunForm>) };
  } catch {
    return DEFAULTS;
  }
}

export function rememberForm(form: RunForm) {
  try {
    localStorage.setItem(KEY, JSON.stringify(form));
  } catch {
    // Private browsing can refuse. The form still works.
  }
}

const number = (text: string) => (text.trim() === "" ? Number.NaN : Number(text));

/** The walk-forward periods in months. */
export function walkMonths(form: RunForm) {
  const months = (years: string) => Math.round(number(years) * 12);
  return { train_months: months(form.trainYears), test_months: months(form.testYears) };
}

/** Converts the form to a request, or explains what is wrong with it. */
export function toRequest(
  form: RunForm,
  kind: "backtest" | "validation",
  source: string,
): RunRequest | string {
  const [cash, spread, slippage, leverage] = [form.cash, form.spread, form.slippage, form.leverage].map(number);
  const walk = walkMonths(form);
  if (!(cash! > 0)) return "Starting cash must be more than zero.";
  if (!(spread! >= 0) || !(slippage! >= 0)) return "Spread and slippage must be zero or more.";
  if (!(leverage! > 0)) return "Maximum leverage must be more than zero.";
  if (form.start && form.end && form.start > form.end) return "The start date is after the end date.";
  if (kind === "validation" && !Object.values(walk).every((months) => months >= 1 && months <= 120)) {
    return "Training and trading periods must be between a month and 10 years.";
  }
  return {
    kind,
    source,
    start: form.start || null,
    end: form.end || null,
    benchmark: form.benchmark.trim() || DEFAULTS.benchmark,
    settings: {
      initial_cash: cash,
      fill_at: form.fillAt,
      max_leverage: leverage,
      costs: { spread_bps: spread, slippage_bps: slippage },
    },
    ...(kind === "validation" && walk),
  };
}
