// @vitest-environment jsdom
// Audit loop, round 17 (the phones': apps/mobile/src/__tests__/auditloop17.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { booksCleared } from "./lib/accountread";
import { parseBook } from "./lib/book";
import { pausedByStops } from "./lib/haltend";
import { homeFacts } from "./lib/statusrows";
import { shellFacts } from "./lib/shellstate";
import { serverNow } from "./lib/serverclock";
import { tradingState } from "./lib/tradingstate";
import { Health as Safety } from "./pages/Safety";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { healthOf } from "./testkit.auditloop16";
import { BOOKS, PAUSED, type Raw17, both, raw17, runOf } from "./testkit.auditloop17";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const link = { offline: false, dbDown: false, since: null };

/** What the frame and the pages build from one moment of the engine's own rows. */
function facts(r: Raw17) {
  at(r.now);
  const run = paperRun(runOf(r)), h = { ...healthOf(r), heartbeat: [r.beat] } as never as { events: never[]; heartbeat: never[]; halts: { session: string }[] };
  const o = { ...emptyOverview(run), heartbeat: h.heartbeat, halts_today: h.halts.filter((x) => x.session === r.now.slice(0, 10)), pending_commands: r.pending ?? [] } as unknown as Overview, book = parseBook(r.kb_book, r.run);
  const f = shellFacts({ run, o, book, events: h.events, link, stored: false, failed: false });
  const home = homeFacts({ run, overview: o, risk: f.risk, engineLive: f.chip.live, engine: f.chip, book, events: h.events } as never);
  return { run, h, o, f, book, home, ts: tradingState(run, o, h.events, serverNow()), ctx: ctxFor(run, { overview: o, red: f.red, risk: f.risk, stops: f.stops, link }) };
}
const DISAGREE = /books and the broker disagree/;
it.each(both(BOOKS))("R17-APP-1: %s (%s %s %s)", async (_what, name, differ, engine) => {
  const x = facts(raw17(name, engine));
  expect(x.book.reconciled?.ok).toBe(false);  // the last close did find a difference
  expect(x.f.red.some((t) => DISAGREE.test(t))).toBe(differ);
  expect(x.home.some((h) => h.key === "book")).toBe(differ);
  await mount(<Safety />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle();
  expect(/^\s*Safety\s*Halted/.test(page())).toBe(differ); if (!differ) expect(page()).not.toMatch(DISAGREE); await unmount();
  await mount(<Positions />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["book", x.run.id], data: x.book }] }); await settle();
  expect(page()).toContain("KO"); expect(/ here, .* at the broker|Cash differs/.test(page())).toBe(differ);
});
it("R17-APP-1: only a fresh, newer check-in that agrees clears it", () => {
  const r = raw17("split-fixed", "fix"), rec = parseBook(r.kb_book, r.run).reconciled, now = Date.parse(r.now), d = r.beat.detail as { reconcile: Record<string, unknown> };
  const beat = (reconcile: unknown, ts = r.beat.ts) => ({ ts, detail: { ...d, reconcile } });
  const cleared = (b: { ts: string; detail: unknown } | null) => booksCleared(rec, b, r.events, now, r.run);
  expect(cleared(r.beat)).toBe(true);
  expect(cleared(null)).toBe(false);
  expect(cleared(beat(undefined))).toBe(false);                                              // the check-in names no comparison (a sale in that minute, main)
  expect(cleared(beat({ ...d.reconcile, ok: false, diffs: [{ kind: "cash" }] }))).toBe(false); // it disagrees itself
  expect(cleared(beat({ ...d.reconcile, ts: "2026-12-09T20:46:07+00:00" }))).toBe(false);     // compared before that close
  expect(cleared(beat({ ...d.reconcile, ts: undefined }))).toBe(false);
  expect(cleared(beat(d.reconcile, "2026-12-10T17:20:00+00:00"))).toBe(false);               // an old check-in
  expect(cleared(beat(d.reconcile, "2026-12-10T17:40:00+00:00"))).toBe(false);               // one from a clock that runs ahead
});
it("R17-APP-1: what the owner accepted is set aside, no other amount and no other run's", () => {
  const r = raw17("accepted-night", "fix"), rec = parseBook(r.kb_book, r.run).reconciled!, now = Date.parse(r.now), c = (x: Partial<typeof rec>, run = r.run, ev = r.events) => booksCleared({ ...rec, ...x }, r.beat, ev, now, run);
  expect(c({})).toBe(true);
  expect(c({}, r.run + 1)).toBe(false); expect(c({}, r.run, [])).toBe(false);
  expect(c({ diffs: [{ symbol: "KO", ledger: 6, broker: 10 }] })).toBe(false);
  expect(c({ diffs: [{ symbol: "KO", ledger: 6, broker: null }] })).toBe(false);
  expect(c({ cashDiff: -40 })).toBe(false); expect(c({ diffs: [], cashDiff: null })).toBe(false);
});
it.each(both(PAUSED))("R17-APP-3: %s (%s, %s, %s, %s)", async (_what, name, line, needsYou, engine) => {
  const x = facts(raw17(name, engine));
  expect(x.ts).toMatchObject({ reason: line, needsYou, tone: needsYou ? "warn" : "calm" });
  await mount(<Safety />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle();
  // on the day itself the halt of three daily stops stands first, as before
  expect(page()).toMatch(name === "three-same" ? /^\s*Safety\s*Halted\s*3 daily stops/ : needsYou ? /^\s*Safety\s*Buying paused\s*Paused after three daily stops/ : /^\s*Safety\s*(Buying paused\s*kaibo still|Running)/);
  if (!needsYou) expect(page().split("Safety checks")[0]).not.toMatch(/three daily stops|3 daily stops/);
});
it("R17-APP-3: resumed on the same day, the pause is over: no halt in force", () => {
  const r = raw17("three-same", "fix"), resumed = { ...r, status: "running" as const, events: [...r.events, { type: "command_resume", ts: "2026-12-16T15:00:07+00:00", run_id: r.run, payload: {} }],
    beat: { ...r.beat, detail: { ...r.beat.detail, trading_state: "active", entry_block: null, entry_block_why: null } } }, x = facts(resumed);  // the command and the check-in after it, made by hand
  expect(x.ts).toMatchObject({ reason: "nothing blocks new buys", needsYou: false }); expect(x.f.red).toEqual([]); expect(x.f.risk.items).toEqual([]);
});
it("R17-APP-3: without the events the reason is not guessed, and another run's commands say nothing", () => {
  const r = raw17("three-owner", "fix"), run = paperRun(runOf(r));
  expect(pausedByStops(run, [], undefined)).toBe(null); expect(pausedByStops(run, [], [])).toBe(null);
  expect(pausedByStops({ ...run, end_reason: null }, [], undefined)).toBe(false);
  expect(pausedByStops(run, [], r.events)).toBe(false);
  expect(pausedByStops(run, [], r.events.map((e) => (e.type.startsWith("command_") ? { ...e, run_id: 99 } : e)))).toBe(true);
  expect(tradingState(run, { heartbeat: [r.beat], pending_commands: [], halts_today: [] } as never, undefined, Date.parse(r.now)).reason).toBe("paused · no new buys until you resume");
});
