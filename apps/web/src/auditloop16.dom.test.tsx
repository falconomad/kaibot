// @vitest-environment jsdom
// Audit loop, round 16 (the phones': apps/mobile/src/__tests__/auditloop16.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { serverNow } from "./lib/serverclock";
import { shellFacts } from "./lib/shellstate";
import { tradingState } from "./lib/tradingstate";
import { Tape } from "./pages/Activity";
import { Health as Safety } from "./pages/Safety";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { OVER, RESTARTED, type Raw, type Said, healthOf } from "./testkit.auditloop16";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const press = async (name: RegExp) => { await act(async () => { ([...document.querySelectorAll("button")].find((b) => name.test(b.textContent ?? "")) as HTMLElement).click(); }); await settle(); };
const link = { offline: false, dbDown: false, since: null };

/** The header's line and Safety, drawn from one moment of the engine's own rows. */
async function draw(r: Raw, status: "running" | "paused" = "running") {
  at(r.now);
  const run = paperRun({ id: r.run, amount_usd: 10_000, status, started_on: "2026-12-07" }), h = healthOf(r) as never as { events: never[]; heartbeat: never[] };
  const o = { ...emptyOverview(run), heartbeat: h.heartbeat, halts_today: r.halts } as unknown as Overview, ts = tradingState(run, o, h.events, serverNow());
  const f = shellFacts({ run, o, book: undefined, events: h.events, link, stored: false, failed: false });
  await mount(<Safety />, { ctx: ctxFor(run, { overview: o, red: f.red, risk: f.risk, stops: f.stops, link }), seeds: [{ key: ["health"], data: h }, { key: ["runProfile", r.run], data: { run_id: r.run, profile: null } }] }); await settle();
  return { ts, f, top: (document.querySelector("main section, section")?.textContent ?? "").replace(/\s+/g, " ") };
}
async function says(s: Said) {
  const { ts, f } = await draw(s.raw, s.status);
  expect(ts).toMatchObject({ tone: s.tone, needsYou: s.needsYou }); expect(ts.reason).toBe(s.line);
  expect(f.dot === "breach").toBe(!!s.red); expect(f.red.length > 0).toBe(!!s.red);
  for (const t of s.page) expect(page()).toContain(t);
  if (s.never) expect(`${ts.label} ${ts.reason} ${page().split("Technical details")[0]} ${JSON.stringify(f.risk)}`).not.toMatch(s.never);
}
it.each(RESTARTED)("must fix 1: a halt of the morning, the engine started again: $name", says);
it.each(OVER)("must fix 2: Activity names the buys the rule's limit of orders left out: %s", async (_what, plan, row, sheet, never) => {
  at("2026-12-17T16:00:00Z"); const run = paperRun({ id: 3, amount_usd: 10_000, started_on: "2026-12-07" });
  await mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["health"], data: { now: "2026-12-17T16:00:00Z", events: [], heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } },
    { key: ["md-plan", 3], data: plan }, { key: ["tape", 3], data: [], infinite: true }, { key: ["md-sold", 3, 50], data: [] }] }); await settle();
  expect(page()).toContain(row); if (never) expect(page()).not.toMatch(never);
  await press(/^\s*Decided|Decided:/); for (const t of sheet) expect(page()).toContain(t); if (never) expect(page()).not.toMatch(never);
});
