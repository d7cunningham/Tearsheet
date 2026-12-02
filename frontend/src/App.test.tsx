import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubHealth(body: object) {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(body)));
}

test("shows the backend version when connected", async () => {
  stubHealth({ status: "ok", version: "1.2.3", storage_writable: true });
  render(<App />);
  expect(await screen.findByText("Connected, v1.2.3")).toBeTruthy();
});

test("warns when storage is not writable", async () => {
  stubHealth({ status: "degraded", version: "1.2.3", storage_writable: false });
  render(<App />);
  expect(await screen.findByText("Storage not writable")).toBeTruthy();
});

test("reports an unreachable backend", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
  render(<App />);
  expect(await screen.findByText("Backend offline")).toBeTruthy();
});
