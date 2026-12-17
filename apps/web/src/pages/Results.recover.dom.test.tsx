// @vitest-environment jsdom
// S7-1 (#1642, audit 7): when the "pot by day" call (kb_equity_series) fails, Results says so with Try again and stops
// asking. Before the fix the retired day-rule block mounted a second reader of the same query, which restarted it, put the
// page back on its skeleton, unmounted the reader and failed again: about 9 calls a second, a skeleton for ever.
// The client here has the app's own defaults (main.tsx), not the test kit's retryOnMount: false, which hid the loop.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Overview } from "../lib/api";
import { ctxFor, emptyOverview, paperRun } from "./testkit";
import { Results } from "./Results";

const calls = vi.hoisted(() => ({ series: 0, fail: true, other: 0 }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  const api = new Proxy({}, { get: (_t, k) => {
    if (k === "equitySeries") return async () => {
      calls.series++;
      if (calls.fail) throw Object.assign(new Error("canceling statement due to statement timeout"), { code: "57014" });
      return [];
    };
    return () => { calls.other++; return never(); };
  } });
  return { ...kit, api };
});

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const run = paperRun({ started_on: "2026-11-16", amount_usd: 100_000 });
const overview: Overview = { ...emptyOverview(run), daily: ["2026-11-16", "2026-11-17", "2026-11-18"]
  .map((s) => ({ session: s, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0, trades: 0 })) };

let root: Root | null = null;
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
async function open(o: Overview) {
  document.body.innerHTML = '<main id="app"></main>';
  root = createRoot(document.getElementById("app")!);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true, staleTime: 60_000, refetchIntervalInBackground: false } } });
  await act(async () => {
    root!.render(
      <QueryClientProvider client={qc}><MemoryRouter initialEntries={["/results"]}><Routes>
        <Route element={<Outlet context={ctxFor(run, { overview: o })} />}><Route path="/results" element={<Results />} /></Route>
      </Routes></MemoryRouter></QueryClientProvider>,
    );
  });
}
const tryAgain = () => [...document.querySelectorAll("button")].find((b) => b.textContent === "Try again");

beforeEach(() => { calls.series = 0; calls.other = 0; calls.fail = true; });
afterEach(async () => { if (root) { const r = root; root = null; await act(async () => r.unmount()); } });

describe("S7-1: Results recovers when the pot by day fails", () => {
  for (const [name, o] of [["with sessions in the overview", overview], ["with no session yet", emptyOverview(run)]] as const) {
    it(`${name}: one call, an error with Try again, no skeleton loop`, async () => {
      await open(o);
      await wait(400);
      expect(calls.series).toBe(1);
      expect(document.querySelector('[role="alert"]')?.textContent).toContain("slow to answer");
      expect(document.querySelector('[aria-label="Loading results"]')).toBeNull();
      expect(tryAgain()).toBeTruthy();
      await wait(400);
      expect(calls.series).toBe(1); // still one: nothing asks again by itself
    });
  }

  it("the retired block opened under the error does not restart the call", async () => {
    await open(overview);
    await wait(50);
    const det = document.querySelector("details");
    if (det) await act(async () => { det.open = true; det.dispatchEvent(new Event("toggle")); });
    await wait(300);
    expect(calls.series).toBe(1);
  });

  it("Try again asks once more and shows the page when the call answers", async () => {
    await open(overview);
    await wait(50);
    calls.fail = false;
    await act(async () => { tryAgain()!.click(); });
    await wait(100);
    expect(calls.series).toBe(2);
    expect(document.body.textContent).not.toContain("The pot by day couldn't load");
    expect(document.body.textContent).not.toContain("slow to answer");
    expect(document.querySelector('[aria-label="Figures"]')).toBeTruthy();
  });
});
