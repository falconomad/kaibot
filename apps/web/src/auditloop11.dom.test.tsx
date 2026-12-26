// @vitest-environment jsdom
// Audit loop, round 11 (the phones': apps/mobile/src/__tests__/auditloop11.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { PART_SAID, STOP_SAID, customBeat, partWeek, stopBook } from "./auditloop11.testkit";
import { parseBook } from "./lib/book";
import { meterLimits } from "./lib/endline";
import { macNotes } from "./lib/macreport";
import { shellFacts } from "./lib/shellstate";
import { Tape } from "./pages/Activity";
import { Positions } from "./pages/Positions";
import { Rule } from "./pages/Rule";
import { Health as Safety } from "./pages/Safety";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

// ---------------------------------------------------------------- R11-APP-1
const RUN = paperRun({ id: 7, amount_usd: 10_000, started_on: "2026-11-16" });
async function pages(step: "sent" | "closed" | "next", older = false) {
  const w = partWeek(step, older); at(w.now);
  const overview = { ...emptyOverview(RUN), heartbeat: [{ process: "engine", ts: w.now, detail: { state: "managing", trading_state: "active", entry_block: null } }] } as unknown as Overview;
  const o = { ctx: ctxFor(RUN, { overview }), seeds: [{ key: ["health"], data: { now: w.now, events: w.events, heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["md-plan", 7], data: w.plan },
    { key: ["book", 7], data: parseBook(w.book, 7) }, { key: ["trades", 7, 0], data: { total: 0, rows: [] } }, { key: ["tape", 7], data: { pages: [w.tape], pageParams: [undefined] } }, { key: ["md-sold", 7, 50], data: [] }] };
  await mount(<Positions />, o); await settle(); const list = page();
  await mount(<Tape />, o); await settle(); const activity = page(), row = [...document.querySelectorAll("button")].find((b) => /decided|Plan for/i.test(b.textContent ?? ""));
  if (row) { await act(async () => row.click()); await settle(); }
  return { list, activity, sheet: page() };
}
it.each(PART_SAID)("R11-APP-1: an order filled in part is never called filled: %s, older database: %s", async (step, older, rows) => {
  const p = await pages(step, older);
  expect(p.list).toContain("At the close of Wed 16 Dec");
  for (const [symbol, line, tag] of rows) expect(p.list).toMatch(new RegExp(`${symbol}\\s?${line}\\s?${tag}`));
  expect(p.activity).not.toContain("all filled");
  if (step === "closed") { expect(p.activity).toContain("1 sold, 2 bought · 2 filled in part"); expect(p.activity).not.toContain("not filled at the close"); }
  const said = step === "sent" ? ["1 of 2 sold so far", "2 of 5 bought so far"] : ["1 of 2 sold", "2 of 5 bought"];
  for (const s of said) expect(p.sheet).toContain(s);
  expect(p.sheet).toContain("its orders went out at the close of Wed 16 Dec");
});
it("R11-APP-1: the day after, the last plan names the part; an older database cannot tell and says no more than it knows", async () => {
  expect((await pages("next")).activity).toContain("Last plan (Wed 16 Dec): 2 of 2 buys filled, 1 in part");
  expect((await pages("next", true)).activity).toMatch(/Last plan \(Wed 16 Dec\): 2 of 2 buys filled(?!,)/);
});

// ---------------------------------------------------------------- R11-APP-2
const link = { offline: false, dbDown: false, since: null }, NOW = "2026-12-16T17:31:00Z";
function custom(level: "aggressive" | "balanced", stop: number | null | undefined, day: number) {
  const run = paperRun({ id: 7, amount_usd: 10_000, level, started_on: "2026-12-07" });
  const o = { ...emptyOverview(run), heartbeat: [customBeat(7, stop, "2026-12-16T17:30:50Z")] } as unknown as Overview;
  return { run, o, f: shellFacts({ run, o, book: parseBook(stopBook(day), 7), link, stored: false, failed: false }) };
}
it.each(STOP_SAID)("R11-APP-2: level %s, own cap %s, the day at %s%%: %s", (level, stop, day, words, red) => {
  at(NOW); const { f } = custom(level, stop, day);
  expect(f.risk.items).toEqual(words ? [words] : []); expect(f.red).toEqual(red ? [words] : []); expect(f.dot).toBe(red ? "breach" : null);
});
it("R11-APP-2: Safety and Rule say Halted and lock the level only when the engine's own stop is reached", async () => {
  at(NOW);
  for (const [stop, halted] of [[null, false], [undefined, true]] as const) {
    const { run, o, f } = custom("aggressive", stop, -5), ctx = ctxFor(run, { overview: o, red: f.red, risk: f.risk, stops: f.stops, link });
    for (const el of [<Safety />, <Rule />]) {
      await mount(el, { ctx, seeds: [{ key: ["health"], data: { now: NOW, events: [], heartbeat: o.heartbeat, halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] }); await settle();
      if (halted) { expect(page()).toMatch(/Daily stop reached \(−3%\)/); continue; }
      expect(page()).not.toMatch(/Daily stop|Halted|No level change/);
      expect(page()).toMatch(/New buys allowed|Now: 5% below/);
    }
  }
});
it("R11-APP-2: the check-in of another run says nothing about this one", () => {
  const run = paperRun({ id: 9, level: "aggressive" }), o = { ...emptyOverview(run), heartbeat: [customBeat(7, null, NOW)] } as unknown as Overview;
  expect(meterLimits(o, run, 0)?.dayStop).toBe(3);
});

// ---------------------------------------------------------------- the backup's new reason
it("the nightly job names the records that are missing from the backup", () => {
  const [n] = macNotes({ mac: { alarms_off: [], daily: { at: "2026-12-26T03:00:00+00:00", failed: ["backup"], why: ["records"] } } });
  expect(n.text.join(" ")).toContain("Some of kaibo's own records could not be read, so they are missing from the backup. Nobody can make them again. Everything else is in it.");
  expect(n.text.join(" ")).not.toContain("The reason is in daily.log"); expect(n.steps).toHaveLength(1);
});
