const MINUS = "−";

/** Formats a fraction as a percentage: 0.1234 becomes "12.3%". */
export function percent(value: number | null | undefined, digits = 1): string {
  if (value == null) return "–";
  const text = `${Math.abs(value * 100).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}%`;
  return value < 0 && Number.parseFloat(text) !== 0 ? MINUS + text : text;
}

/** Like `percent`, with a plus sign on gains. */
export function signedPercent(value: number | null | undefined, digits = 1): string {
  const text = percent(value, digits);
  return value != null && value > 0 && Number.parseFloat(text) !== 0 ? `+${text}` : text;
}

export function decimal(value: number | null | undefined, digits = 2): string {
  if (value == null) return "–";
  const text = Math.abs(value).toFixed(digits);
  return value < 0 && Number(text) !== 0 ? MINUS + text : text;
}

export function dollars(value: number, digits = 0): string {
  const text = Math.abs(value).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return value < 0 ? MINUS + text : text;
}

/** Shortens large amounts: 478,834,000,000 becomes "$478.8B". */
export function money(value: number | null | undefined): string {
  if (value == null) return "–";
  if (value === 0) return "$0";
  const size = Math.abs(value);
  const [unit, letter] = size >= 1e12 ? [1e12, "T"] : size >= 1e9 ? [1e9, "B"] : size >= 1e6 ? [1e6, "M"] : [1e3, "K"];
  const text = `$${(size / unit).toFixed(letter === "T" ? 2 : 1)}${letter}`;
  return value < 0 ? MINUS + text : text;
}

/** Formats a valuation multiple. */
export const times = (value: number | null | undefined) =>
  value == null ? "–" : `${decimal(value, value < 10 ? 2 : 1)}×`;

export function shares(value: number): string {
  const text = Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: 2 });
  return value < 0 ? MINUS + text : text;
}

/** Formats an ISO date as "2 Dec 2026", without shifting it between time zones. */
export function day(iso: string): string {
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}
