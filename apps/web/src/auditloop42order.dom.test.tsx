// @vitest-environment jsdom
// Audit round 42 (second check of round 41): "Since you last looked" inside the real InOrder (Home's notices), lazily loaded, answers arriving later.
import { expect, it, vi, afterEach } from "vitest";
import { Activity, lazy, Suspense, type ComponentType } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { Holding, InOrder } from "./components/Reserve";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
const gate = vi.hoisted(() => ({ open: [] as (() => void)[], fill: null as unknown }));
vi.mock("./lib/api", async () => { const kit = await import("./pages/testkit-api"); return { ...kit, api: new Proxy({}, { get: (_t, k) => () => new Promise((r) => gate.open.push(() => r(k === "health" ? { events: [], halts: [], heartbeat: [] } : [gate.fill]))) }) }; });
(globalThis as any).IS_REACT_ACT_ENVIRONMENT = false;
const run = paperRun(), H = 3_600_000, ctx = ctxFor(run, { overview: emptyOverview(run) });
let root: Root; const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const say = () => { const b = document.getElementById("below")!; return `below ${b.closest("[hidden]") ? "held back" : "SHOWN"}, card ${document.querySelector(".since-card") ? (document.querySelector(".since-card")!.closest("[hidden]") ? "hidden" : "shown") : "not there"}`; };
afterEach(() => { root.unmount(); localStorage.clear(); gate.open = []; });
for (const how of ["lazy", "direct", "lazy+health cached", "ahead"]) it(`nothing under it is shown before its answers are in: ${how}`, async () => {
  const at = Date.now();
  gate.fill = { kind: "fill", ts: new Date(at - H).toISOString(), symbol: "AAPL", side: "buy", qty: 5, px: 100, strategy: "trend_momentum", trade_id: 1, coid: "a" };
  localStorage.setItem(`kb.lastLook.${run.id}`, JSON.stringify({ at: at - 72 * H, prev: null }));
  const load = () => import("./components/SinceLastLook") as Promise<{ default: ComponentType<{ run: typeof run }> }>;
  const C = how !== "direct" ? (await load(), lazy(async () => { await wait(100); return load(); })) : (await load()).default;
  document.body.innerHTML = '<div id="app"></div>'; root = createRoot(document.getElementById("app")!);
  const c = new QueryClient(); if (how.includes("cached")) c.setQueryData(["health"], { events: [], halts: [], heartbeat: [] });
  const draw = (mode: "visible" | "hidden") => root.render(<QueryClientProvider client={c}><MemoryRouter><Routes><Route element={<Outlet context={ctx} />}><Route index element={<Activity mode={mode}>
    <InOrder parts={[<Suspense fallback={<Holding />}><C run={run} /></Suspense>, <p id="below">below</p>]} /></Activity>} /></Route></Routes></MemoryRouter></QueryClientProvider>);
  if (how === "ahead") { draw("hidden"); await wait(300); } draw("visible");
  await wait(400); const before = say();
  gate.open.forEach((f) => f()); await wait(200); const after = say();
  expect(gate.open.length).toBeGreaterThan(0);
  expect(before).toContain("held back");
  expect(after).toBe("below SHOWN, card shown");
});
