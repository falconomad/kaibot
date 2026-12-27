// @vitest-environment jsdom
// Audit rounds 40 and 41 (R41-WEB-1): "Since you last looked" on a kept page (components/KeptPages): coming back to Home from
// another page days later, and Home built ahead of its first visit.
import { afterEach, expect, it, vi } from "vitest";
import { act, type ReactElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import SinceLastLook from "./components/SinceLastLook";
import { KeptPages } from "./components/KeptPages";
import { ctxFor, emptyOverview, paperRun, seededClient } from "./pages/testkit";
vi.mock("./lib/api", async () => { const kit = await import("./pages/testkit-api"); const never = () => new Promise<never>(() => {}); return { ...kit, api: new Proxy({}, { get: () => never }) }; });
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const run = paperRun(), H = 3_600_000, ctx = ctxFor(run, { overview: emptyOverview(run) });
let root: Root, go: (s: string) => void, now = 0;
const fill = (symbol: string, at: number) => ({ kind: "fill", ts: new Date(at).toISOString(), symbol, side: "buy", qty: 5, px: 100, strategy: "trend_momentum", trade_id: 1, coid: symbol });
const home = <SinceLastLook run={run} />;
const tabs: Record<string, ReactElement> = { "/": home, "/positions": <p>Portfolio</p> };
const Layout = ({ ready }: { ready: boolean }) => { go = useNavigate(); return <KeptPages context={ctx} tabs={tabs} ready={ready} />; };
async function app(path: string, fills: unknown[], ready = false) {
  document.body.innerHTML = '<div id="app"></div>'; root = createRoot(document.getElementById("app")!);
  const c = seededClient([{ key: ["health"], data: { events: [], halts: [], heartbeat: [] } }, { key: ["tape-since", run.id], data: fills }]);
  await act(async () => { root.render(<QueryClientProvider client={c}><MemoryRouter initialEntries={[path]}><Routes><Route element={<Outlet context={ctx} />}><Route element={<Layout ready={ready} />}><Route index element={home} /><Route path="positions" element={<p>Portfolio</p>} /></Route></Route></Routes></MemoryRouter></QueryClientProvider>); });
}
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const to = async (p: string) => { await act(async () => { go(p); }); await wait(60); };
const look = () => act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
const card = () => { const e = document.querySelector<HTMLElement>(".since-card"); return !e || e.closest('[style*="display: none"]') ? null : e.textContent; };
afterEach(async () => { await act(async () => root.unmount()); vi.restoreAllMocks(); localStorage.clear(); });

it("A: read on Monday, left on Portfolio; the tab is opened on Tuesday and Home chosen", async () => {
  const mon = Date.parse("2026-12-07T14:00:00Z"), fri = mon - 72 * H; now = mon;
  vi.spyOn(Date, "now").mockImplementation(() => now);
  localStorage.setItem(`kb.lastLook.${run.id}`, JSON.stringify({ at: fri, prev: null }));
  await app("/", [fill("AAPL", mon - 60 * H)]);
  expect(card()).toContain("Bought AAPL");
  await to("/positions");
  for (const d of [1, 2, 3]) { now = mon + 24 * d * H; await look(); await to("/"); expect(card()).toBeNull(); await to("/positions"); }
});
it("B: opened on Portfolio (Home built ahead), Home first seen 20 minutes later, tab left for a minute", async () => {
  const mon = Date.parse("2026-12-07T14:00:00Z"), fri = mon - 72 * H; now = mon;
  vi.spyOn(Date, "now").mockImplementation(() => now);
  localStorage.setItem(`kb.lastLook.${run.id}`, JSON.stringify({ at: fri, prev: null }));
  await app("/positions", [fill("AAPL", mon - 60 * H)], true);
  await wait(600);
  expect(JSON.parse(localStorage.getItem(`kb.lastLook.${run.id}`)!).at).toBe(fri); // Home is not looked at yet
  now = mon + 20 * 60_000; await to("/"); expect(card()).toContain("Bought AAPL");
  now += 60_000; await look(); expect(card()).toContain("Bought AAPL");
});
