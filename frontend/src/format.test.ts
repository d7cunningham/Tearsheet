import { expect, test } from "vitest";

import { day, decimal, dollars, money, percent, signedPercent, times } from "./format";

test("formats numbers", () => {
  expect(percent(0.1234)).toBe("12.3%");
  expect(percent(-12.5)).toBe("−1,250.0%");
  expect(percent(null)).toBe("–");
  expect(signedPercent(0.05)).toBe("+5.0%");
  expect(decimal(-0.456)).toBe("−0.46");
  expect(dollars(-1234.5, 2)).toBe("−$1,234.50");
});

test("shortens large amounts", () => {
  expect(money(478_834_000_000)).toBe("$478.8B");
  expect(money(-2.5e12)).toBe("−$2.50T");
  expect(money(0)).toBe("$0");
  expect(times(38.59)).toBe("38.6×");
  expect(times(1.5)).toBe("1.50×");
});

test("never shows a sign on a rounded zero", () => {
  expect(percent(-0.00001)).toBe("0.0%");
  expect(signedPercent(0.00001)).toBe("0.0%");
  expect(decimal(-0.001)).toBe("0.00");
});

test("dates don't shift between time zones", () => {
  expect(day("2024-01-01")).toBe("1 Jan 2024");
});
