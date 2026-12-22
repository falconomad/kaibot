// @vitest-environment jsdom
// D7-1 shared tile (#1660, motion_loading_v5.md section 1): the pressed holding row and its position page name the
// company tile and the ticker (kb-tile-<SYMBOL>, kb-sym-<SYMBOL>, class kb-tile), only while the navigation runs; a
// position opened any other way has no names; the names go a moment after the page is left.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, Suspense } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TopHoldings, type HoldingRowData } from "./components/TopHoldings";
import { TradeDetailPage } from "./pages/TradeDetail";
import { RELEASE_MS, WAIT_MS, releaseTile, resetSharedTile, shareTile, symName, tileName } from "./lib/sharedTile";
import vtCss from "./navtransitions.css?raw";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(async () => { await act(async () => root?.unmount()); root = null; resetSharedTile(); vi.useRealTimers(); document.body.innerHTML = ""; });

const row = (symbol: string, key: string, to: string): HoldingRowData => ({ key, symbol, value: 1000, gain: 10, to, bar: null, sub: null });
const run = { id: 1, created_at: "2026-11-02T14:00:00Z", amount_usd: 10000, status: "running", end_reason: null, peak_equity: null, kind: "paper", label: "Paper 1" };
const trade = (id: number, symbol: string) => ({ id, run_id: 1, signal_id: null, strategy: "spy_late_momentum", symbol, entry_ts: "2026-11-17T15:00:00Z", exit_ts: null,
  qty: 3, entry_px: 200, exit_px: null, stop_px: 195, target_px: 210, risk_usd: 15, exit_reason: null, pnl_usd: null, verdict: null });

async function app(path: string, rows: HoldingRowData[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["trade", "7"], { trade: trade(7, "NVDA"), run, gate: null, room: null, fills: [] });
  client.setQueryData(["stockSummary", "NVDA"], null);
  const el = document.createElement("div"); document.body.append(el);
  root = createRoot(el);
  await act(async () => root!.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Suspense fallback={null}><Routes>
    <Route path="/" element={<TopHoldings rows={rows} max={5} />} />
    <Route path="/positions/:id" element={<TradeDetailPage />} />
    <Route path="*" element={<p>other</p>} />
  </Routes></Suspense></MemoryRouter></QueryClientProvider>));
  for (let i = 0; i < 20 && path.startsWith("/positions/") && !document.querySelector("h1"); i++) await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
}
const named = () => [...document.querySelectorAll<HTMLElement>("*")].filter((e) => e.style.viewTransitionName)
  .map((e) => `${e.style.viewTransitionName}/${e.style.getPropertyValue("view-transition-class")}`);

describe("the shared tile", () => {
  it("names are idents: a dotted ticker is safe", () => {
    expect(tileName("BRK.B")).toBe("kb-tile-BRK_B");
    expect(symName("NVDA")).toBe("kb-sym-NVDA");
  });

  it("nothing is named before a press; the pressed row alone is named, and its position page matches it", async () => {
    // a symbol listed twice (an intraday position and a multi-day holding): only the pressed row
    await app("/", [row("NVDA", "d-NVDA", "/positions/7"), row("NVDA", "m-x-NVDA", "/positions"), row("AAPL", "d-AAPL", "/positions/8")]);
    expect(named()).toEqual([]);
    const buttons = document.querySelectorAll<HTMLButtonElement>("button.hold-row");
    let atPress: string[] = [];
    // the names are in the page before the navigation's transition takes its picture (flushSync, then navigate)
    const observer = new MutationObserver(() => { if (!atPress.length) atPress = named(); });
    observer.observe(document.body, { attributes: true, subtree: true, attributeFilter: ["style"] });
    await act(async () => { buttons[0].click(); });
    for (let i = 0; i < 20 && !document.querySelector("h1"); i++) await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    observer.disconnect();
    expect(atPress).toEqual(["kb-tile-NVDA/kb-tile", "kb-sym-NVDA/kb-tile"]);
    // now on the position page of NVDA: its header carries the same two names
    expect(document.querySelector("h1")).not.toBeNull();
    expect(named()).toEqual(["kb-tile-NVDA/kb-tile", "kb-sym-NVDA/kb-tile"]);
  });

  it("a row whose position is not loaded yet keeps the page on screen for at most 300 ms, then opens it", async () => {
    await app("/", [row("AAPL", "d-AAPL", "/positions/8")]);
    const t0 = performance.now();
    await act(async () => { document.querySelector<HTMLButtonElement>("button.hold-row")!.click(); });
    expect(document.querySelector("button.hold-row")).not.toBeNull(); // still on Home: no blank page, no skeleton yet
    for (let i = 0; i < 40 && document.querySelector("button.hold-row"); i++) await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(document.querySelector("button.hold-row")).toBeNull();
    expect(performance.now() - t0).toBeGreaterThanOrEqual(WAIT_MS - 20);
    expect(performance.now() - t0).toBeLessThan(WAIT_MS + 400);
  });

  it("a row to Portfolio (not a position page) names nothing", async () => {
    await app("/", [row("NVDA", "m-x-NVDA", "/positions")]);
    await act(async () => { document.querySelector<HTMLButtonElement>("button.hold-row")!.click(); });
    expect(named()).toEqual([]);
  });

  it("a position opened from a link or a deep link has no names: the plain slide", async () => {
    await app("/positions/7", []);
    expect(document.querySelector("h1")).not.toBeNull();
    expect(named()).toEqual([]);
  });

  it("leaving the page releases the names after the tile's transition, not before (Back pairs them with the row)", async () => {
    shareTile("NVDA", "d-NVDA");
    await app("/positions/7", []);
    expect(named()).toHaveLength(2);
    vi.useFakeTimers();
    await act(async () => root!.unmount()); root = null;
    await app("/", [row("NVDA", "d-NVDA", "/positions/7")]);
    expect(named()).toEqual(["kb-tile-NVDA/kb-tile", "kb-sym-NVDA/kb-tile"]); // the row, in the new page of a Back
    await act(async () => { vi.advanceTimersByTime(RELEASE_MS); });
    expect(named()).toEqual([]);
  });

  it("a release for another symbol, or a new press before the timer, keeps the current names", async () => {
    vi.useFakeTimers();
    shareTile("NVDA", "d-NVDA");
    releaseTile("NVDA");
    shareTile("AAPL", "d-AAPL");
    releaseTile("NVDA");
    vi.advanceTimersByTime(RELEASE_MS * 2);
    await app("/", [row("AAPL", "d-AAPL", "/positions/8")]);
    expect(named()).toEqual(["kb-tile-AAPL/kb-tile", "kb-sym-AAPL/kb-tile"]);
  });

  it("the tile's move is 320 ms on --ease, transform-only images, and nothing moves with reduced motion", () => {
    expect(vtCss).toMatch(/::view-transition-group\(\.kb-tile\) \{ animation-duration: var\(--d-slow\); animation-timing-function: var\(--ease\); \}/);
    expect(vtCss).toMatch(/prefers-reduced-motion: reduce\) \{\s*::view-transition-group\(\*\), ::view-transition-old\(\*\), ::view-transition-new\(\*\) \{ animation: none !important; \}/);
  });
});
