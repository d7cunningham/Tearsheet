import { expect, test } from "vitest";

import { day, decimal, dollars, percent, signedPercent } from "./format";

test("formats numbers", () => {
  expect(percent(0.1234)).toBe("12.3%");
  expect(percent(-12.5)).toBe("−1,250.0%");
  expect(percent(null)).toBe("–");
  expect(signedPercent(0.05)).toBe("+5.0%");
  expect(decimal(-0.456)).toBe("−0.46");
  expect(dollars(-1234.5, 2)).toBe("−$1,234.50");
});

test("never shows a sign on a rounded zero", () => {
  expect(percent(-0.00001)).toBe("0.0%");
  expect(signedPercent(0.00001)).toBe("0.0%");
  expect(decimal(-0.001)).toBe("0.00");
});

test("dates don't shift between time zones", () => {
  expect(day("2024-01-01")).toBe("1 Jan 2024");
});
