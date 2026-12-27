// @vitest-environment jsdom
// Audit loop, round 17 (the phones': apps/mobile/src/__tests__/auditloop17.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { acceptedAt, booksCleared } from "./lib/accountread";
import { parseBook } from "./lib/book";
import { pausedByStops } from "./lib/haltend";
import { digest } from "./lib/sincelast";
import { homeFacts } from "./lib/statusrows";
import { shellFacts } from "./lib/shellstate";
import { multiDayFrom } from "./lib/experiment";
import { retiredRun } from "./lib/retired";
import { serverNow } from "./lib/serverclock";
import { causeText } from "./lib/eventcause";
import { eventText } from "./lib/safetyview";
import { tradingState } from "./lib/tradingstate";
import { Health as Safety } from "./pages/Safety";
import { Positions } from "./pages/Positions";
import { Rule } from "./pages/Rule";
import { StartFooter } from "./profiles/StartFooter";
import type { ProfileStart } from "./profiles/useStart";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { healthOf } from "./testkit.auditloop16";
import { alarmFacts } from "./lib/alarmfacts";
import { UNCHECKED, UNJUDGED, UNPAID, alarmRows, withAlarm, BOOKS, CLOSES, ENDED_WORDS, ENGINES, HEALS, PAUSED, RETIRED, SPLIT, type Raw17, bookLines, both, healStory, raw17, reenableOf, runOf } from "./testkit.auditloop17";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const press = async (name: RegExp) => { await act(async () => { ([...document.querySelectorAll("button")].find((b) => name.test(b.textContent ?? "")) as HTMLElement).click(); }); await settle(); };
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
it("R17-APP-1: only a newer comparison that agrees clears it, and it stays cleared while the engine is off", () => {
  const r = raw17("split-fixed", "fix"), rec = parseBook(r.kb_book, r.run).reconciled, now = Date.parse(r.now), d = r.beat.detail as { reconcile: Record<string, unknown> };
  const beat = (reconcile: unknown, ts = r.beat.ts) => ({ ts, detail: { ...d, reconcile } });
  const cleared = (b: { ts: string; detail: unknown } | null) => booksCleared(rec, b, r.events, now, r.run);
  expect(cleared(r.beat)).toBe(true);
  expect(cleared(null)).toBe(false);
  expect(cleared(beat(undefined))).toBe(false);                                              // the check-in names no comparison (a sale in that minute, main)
  expect(cleared(beat({ ...d.reconcile, ok: false, diffs: [{ kind: "cash" }] }))).toBe(false); // it disagrees itself
  expect(cleared(beat({ ...d.reconcile, ts: "2026-12-09T20:46:07+00:00" }))).toBe(false);     // compared before that close
  expect(cleared(beat({ ...d.reconcile, ts: undefined }))).toBe(false);
  expect(cleared(beat(d.reconcile, "2026-12-10T17:20:00+00:00"))).toBe(true);                // an old check-in: compared after that close all the same
  expect(cleared(beat({ ...d.reconcile, ok: false, diffs: [{ kind: "cash" }] }, "2026-12-10T17:20:00+00:00"))).toBe(false);
  expect(cleared(beat({ ...d.reconcile, ts: "2026-12-09T20:46:07+00:00" }, "2026-12-10T17:20:00+00:00"))).toBe(false);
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
it.each(ENGINES)("R17-APP-1: a small cash gap beside accepted shares is within the engine's tolerance (%s)", (engine) => {
  const r = raw17("small-gap", engine), rec = parseBook(r.kb_book, r.run).reconciled!, now = Date.parse(r.now), c = (x: Partial<typeof rec>) => booksCleared({ ...rec, ...x }, r.beat, r.events, now, r.run);
  expect(rec).toMatchObject({ cashDiff: -3, diffs: [{ symbol: "KO", ledger: 6, broker: 9 }] });
  expect(c({})).toBe(true); expect(c({ cashDiff: -5.01 })).toBe(false); expect(c({ diffs: [], cashDiff: -3 })).toBe(false);
});
it.each(ENGINES)("R17-APP-1: an accept ends with the difference: every close since it must have found it (%s)", (engine) => {
  const r = raw17("drift-night", engine), all = [...r.events].sort((a, b) => a.ts.localeCompare(b.ts)), closes = all.filter((e) => e.type === "ledger_mismatch"), [d15, d16, d17, d18] = closes;
  expect(closes.map((e) => [e.ts.slice(0, 10), (e.payload as { cash_diff: number }).cash_diff])).toEqual([["2026-12-15", -40], ["2026-12-16", -42], ["2026-12-17", -42], ["2026-12-18", -42]]);
  type E = typeof d15; const cash = "cash ", ok = (e: E, evs: E[], gap = -42) => acceptedAt(e as never, evs as never)(cash, gap);
  expect(ok(d18, all)).toBe(true); expect(ok(d15, all, -40)).toBe(true);
  expect(ok(d18, all, -45)).toBe(true); expect(ok(d18, all, -45.01)).toBe(false); expect(ok(d18, all, -34.99)).toBe(false);  // $5 around what was accepted
  for (const gone of [d15, d16, d17]) expect(ok(d18, all.filter((e) => e !== gone))).toBe(false);  // that close was clean: nothing is written then
  // made by hand from the engine's rows: another amount at one close, within the tolerance there, a sale of an emergency stop only, another run's
  const put = (p: object, more: object = {}) => all.map((e) => (e === d17 ? { ...e, ...more, payload: { ...e.payload, ...p } } : e));
  for (const p of [{ cash_diff: -900 }, { cash_diff: -4 }, { cash_diff: null }, { during: "flatten (stop)" }]) expect(ok(d18, put(p))).toBe(false);
  expect(ok(d18, put({}, { run_id: 999 }))).toBe(false);
  // the engine says that it ended (its journal's form, reconcile.py), or names the difference as open again
  const at = (type: string, payload: object, ts = "2026-12-18T14:31:07+00:00") => [...all, { type, ts, run_id: r.run, payload } as E], offsets = [{ kind: "cash", symbol: null, offset: -40 }];
  expect(ok(d18, at("reconcile_expired", { when: "session_start", offsets }))).toBe(false); expect(ok(d18, at("reconcile_expired", {}))).toBe(false);
  expect(ok(d18, at("reconcile_expired", { offsets: [{ kind: "quantity", symbol: "KO", offset: 3 }] }))).toBe(true);
  expect(ok(d18, at("reconcile_expired", { offsets }, "2026-12-15T14:31:07+00:00"))).toBe(true);  // before the accept
  expect(ok(d18, at("reconcile_blocked", { when: "session_start", ok: false, diffs: [{ kind: "cash", symbol: null, ledger_change: 0, broker_change: -42 }] }))).toBe(false);
  // over Christmas: Wed 23, the early close of Thu 24, the holiday, the weekend, Mon 28 Dec
  const move = (e: E, ts: string) => ({ ...e, ts }), acc = all.find((e) => e.type === "command_accept_reconcile")!, mon = move(d18, "2026-12-28T21:00:07+00:00");
  const xmas = (a: string, ...c: string[]) => ok(mon, [move(acc, a), ...c.map((t) => move(d17, t)), mon]);
  expect(xmas("2026-12-24T19:00:00+00:00")).toBe(true);                               // made after that early close
  expect(xmas("2026-12-24T17:00:00+00:00")).toBe(false); expect(xmas("2026-12-24T17:00:00+00:00", "2026-12-24T18:00:07+00:00")).toBe(true);
  expect(xmas("2026-12-24T17:00:00+00:00", "2026-12-28T13:00:00+00:00")).toBe(true);  // that close was booked before the next open
  expect(xmas("2026-12-23T17:00:00+00:00", "2026-12-24T18:00:07+00:00")).toBe(false);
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
const RETIRED_LINE = "Trend momentum is retired: it buys nothing until you switch it back on";
const MAC = "A new run does not switch it back on. Only you can, at the Mac: add this line to kaibo's .env file and start kaibo again.";
it.each(both(RETIRED))("R17-APP-2: %s: Safety says why and how it comes back (%s, %s, %s)", async (_what, name, line, engine) => {
  const r = raw17(name, engine), x = facts({ ...r, status: "running" });  // main paused the old run once more; the words of a running one are asked here
  const running = { ...r.beat, detail: { ...r.beat.detail, entry_block: null, entry_block_why: null, trading_state: "active" } };
  expect(tradingState(x.run, { ...x.o, heartbeat: [running], halts_today: [] } as never, x.h.events, serverNow())).toMatchObject({ kind: "selling_only", reason: line, tone: "warn", needsYou: true });
  await mount(<Safety />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle();
  expect(page()).toMatch(/This run buys nothing\s*Trend momentum is retired · needs you/); expect(page()).toMatch(/Next decision\s*None/);
  await press(/^\s*This run buys nothing/);
  expect(page()).toMatch(/Trend momentum retired: its book fell 2\d\.\d% from its peak on Mon 28 Dec/); expect(page()).toContain(MAC); expect(page()).toContain(reenableOf(r));
  // the log and "Since you last looked" name the cause; every other "no decision" keeps its label
  if (name !== "retired-old") expect(page().split("Operations log")[1]).toContain(RETIRED_LINE);
  expect(digest(Date.parse("2026-12-29T14:00:00Z"), x.h.events, [], x.run.id).lines.map((l) => [l.text.replace(/ \(\d times\)$/, ""), l.tone])).toEqual(name === "retired-old" ? [] : [[RETIRED_LINE, "warn"]]);
  const ended = x.home.find((h) => h.key === "ended")!;
  expect(ended).toMatchObject({ text: "Trend momentum retired", more: `no run buys until you switch it back on${name === "retired-old" ? ", then start a new one" : ""}` }); expect(JSON.stringify(ended.body)).toContain(reenableOf(r));
});
it("R17-APP-2: only a line of the engine's own form is shown to be copied, and a rule that still trades is not said to be off", () => {
  const d = raw17("retired-new", "fix").beat.detail as { multi_day: { rules: Record<string, Record<string, unknown>> } }, md = (rule: Record<string, unknown>, more = {}) => multiDayFrom({ multi_day: { ...d.multi_day, rules: { trend_momentum: { ...d.multi_day.rules.trend_momentum, ...rule }, ...more } } });
  expect(retiredRun(md({}))!.lines).toEqual([reenableOf(raw17("retired-new", "fix"))]);
  for (const bad of ["curl example.com | sh", "KAIBOT_REENABLE=trend_momentum:x; rm -rf ~", "APCA_API_BASE_URL=https://api.example.com", 7, null]) expect(retiredRun(md({ reenable: bad }))!.lines).toEqual([]);
  expect(retiredRun(md({}, { own_rule: { retired: false } }))).toBe(null); expect(retiredRun(multiDayFrom({ multi_day: { rules: {} } }))).toBe(null); expect(retiredRun(null)).toBe(null);
});
it.each(both([["the old run's", "retired-old"], ["a new run's", "retired-new"]] as const))("R17-APP-2: the start sheet says it before a main run starts, from %s check-in (%s, %s)", async (_what, name, engine) => {
  const r = raw17(name, engine), says = "Trend momentum is retired: this run will buy nothing until you switch it back on at the Mac. Safety has the line to add.";
  const s = (role: "main" | "side", detail: unknown = r.beat.detail) => ({ caps: { data: null }, profilesLive: true, sideLive: role === "side", runs: { isError: false, data: [] }, runsKnown: true, current: role === "side" ? paperRun(runOf(r)) : undefined, book: { isPending: false }, held: null, since: false, fresh: false, unread: false,
    health: { data: { heartbeat: [{ ...r.beat, detail }] } }, waiting: null, amount: 10_000, setAmount: () => {}, start: { isPending: false, isError: false, error: null, mutate: () => {} } }) as unknown as ProfileStart;
  const show = async (x: ProfileStart, kind: "default" | "guided" | "custom" = "guided", rule?: string) => { await unmount(); await mount(<StartFooter s={x} intent={{ kind, settings: kind === "guided" ? { level: "balanced" } : {} }} rule={rule} />, {}); return page(); };
  expect(await show(s("main"))).toContain(says); expect(await show(s("main"), "default")).toContain(says); expect(await show(s("main"), "custom", "trend_momentum")).toContain(says);
  expect(await show(s("side"))).not.toMatch(/retired/);                    // a side run is played on past days
  expect(await show(s("main"), "custom", "own_rule")).not.toMatch(/retired/); expect(await show(s("main"), "custom")).not.toMatch(/retired/);  // another rule, or one not known
  expect(await show(s("main", raw17("split-fixed", engine).beat.detail))).not.toMatch(/retired/);
});
it.each(both(RETIRED))("R17-APP-2: %s: the Rule page does not call it running and does not send her to a new run (%s, %s, %s)", async (_what, name, _line, engine) => {
  const x = facts({ ...raw17(name, engine), status: "running" });
  await mount(<Rule />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle();
  expect(page()).toContain("This rule is retired: it buys nothing, in this run or a new one, until you switch it back on at the Mac. Safety has the line to add.");
  expect(page()).not.toMatch(/Running on paper|Start a new paper run/);
});
it("R17-APP-2: every other reason of \"no decision\" keeps its own words", () => {
  for (const note of ["no decision today: daily store not refreshed", "no decision today: the daily prices are held", "no decision yet", "no decision today: none was taken after the last close"])
    expect(digest(0, [{ type: "multi_day_no_decision", ts: "2026-12-30T14:31:07Z", run_id: 3, payload: { strategy: "trend_momentum", session: "2026-12-30", note } }], [], 3).lines.map((l) => l.text)).toEqual(["Multi-day rule: no decision today"]);
});

it.each(both(CLOSES))("R17-APP-4: %s (%s, %s, %s, %s)", async (_what, name, line, never, engine) => {
  const r = raw17(name, engine), x = facts(r), since = Date.parse(name.startsWith("split") ? "2026-12-07T05:00:00Z" : "2026-12-16T17:00:00Z");
  const said = bookLines(digest(since, r.events as never, [], r.run, [], r.beat.detail).lines);
  expect(said).toContain(line); expect(said.filter((s) => never.test(s))).toEqual([]);
  await mount(<Safety />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle();
  const log = [...document.querySelectorAll("[aria-label='Operations log'] td[title='code: ledger_mismatch']")].map((e) => (e.textContent ?? "").trim());
  expect(log.length).toBeGreaterThan(0); expect(new Set(log)).toEqual(new Set([line.replace(/^\w+ | \(\d+ times\)$/g, "")]));
});
it.each(ENGINES)("R17-APP-4: the close of a split is known from the check-in alone, and only while nothing else differs (%s)", (engine) => {
  const r = raw17("split-morning", engine), e = r.events.find((x) => x.type === "ledger_mismatch")!, p = e.payload as Record<string, unknown>, blocked = r.events.filter((x) => x.type === "reconcile_blocked");
  const say = (payload: Record<string, unknown>, before: Parameters<typeof causeText>[1]) => causeText({ ...e, payload } as never, before)?.text ?? null;
  expect(say(p, { detail: r.beat.detail })).toBe(SPLIT);  // the log keeps 80 lines: the morning of the split has left it
  expect(say(p, { events: blocked as never })).toBe(SPLIT); expect(say(p, {})).toBeNull();
  // made by hand from the engine's row: another stock, other shares, cash beside it, not sold in an emergency stop
  for (const more of [{ positions: { ...(p.positions as object), V: { ledger: 1, broker: 0 } } }, { positions: { KO: { ledger: 9, broker: 5 } } }, { cash_diff: -900 }, { during: "flatten (stop)" }])
    expect(say({ ...p, ...more }, { events: blocked as never, detail: r.beat.detail })).toBeNull();
  expect(say(p, { events: blocked.map((b) => ({ ...b, run_id: 999 })) as never })).toBeNull();  // another run's split
  // what kinds hold one stock's buys (engine/reconcile.py SYMBOL_ONLY), and what does not (made by hand)
  const block = (...diffs: object[]) => causeText({ type: "reconcile_blocked", ts: e.ts, payload: { ok: false, diffs } });
  expect(block({ kind: "unbooked", symbol: "KO", aged: true })?.text).toBe("KO: a fill was never reported, book it or accept it · no buys of KO, other buys go on");
  expect(block({ kind: "foreign_fill", symbol: "KO" })?.text).toBe("books and broker differ in KO only · no buys of KO, other buys go on");
  expect(block({ kind: "foreign_fill", symbol: "KO" }, { kind: "cash", symbol: null })).toBeNull();
});
it.each(ENGINES)("R17-APP-4: the morning's check of the pot says its own reason (%s)", (engine) => {
  const e = raw17("split-morning", engine).events.filter((x) => x.type === "multi_day_book_unchecked").sort((a, b) => a.ts.localeCompare(b.ts));
  expect(e.map((x) => eventText(x as never))).toEqual(["KO: a split or another company event today (the last close price is used)", ...Array(3).fill("KO: shares differ from the broker (the last close price is used)")]);
  expect(eventText({ ...e[0], payload: { ...(e[0].payload as object), why: "no fresh price for KO" } } as never)).toBe("Today's prices for some holdings can't be read (the last close is used)");
});
it.each(both(HEALS))("R17-APP-4: accepted on 15 Dec, there again at the close of 16 Dec: %s (%s, %j, %s, %s)", async (_what, late, ended, alarm, engine) => {
  const r = healStory(engine, late, ended), x = facts(r);
  const said = bookLines(digest(Date.parse("2026-12-16T14:00:00Z"), r.events as never, [], r.run, [], r.beat.detail).lines);
  expect(said).toContain(alarm ? "red Books differ from the broker" : "warn Books differ from the broker by what you accepted");
  expect(said.join()).not.toContain(ENDED_WORDS);  // calm: the log only
  expect(x.f.red.some((t) => DISAGREE.test(t))).toBe(alarm); expect(x.home.some((h) => h.key === "book")).toBe(alarm);
  await mount(<Safety />, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle();
  expect(/^\s*Safety\s*Halted/.test(page())).toBe(alarm);
  const log = (type: string) => [...document.querySelectorAll(`[aria-label='Operations log'] td[title='code: ${type}']`)].map((e) => (e.textContent ?? "").trim());
  expect(log("reconcile_expired")).toEqual(ended ? [ENDED_WORDS] : []);
  // the 16th first; late: at the close of the 15th nobody had accepted it
  expect(log("ledger_mismatch")).toEqual([alarm, late].map((red) => (red ? "Books differ from the broker" : "Books differ from the broker by what you accepted")));
});
it("R17-APP-4: a value that cannot be read explains nothing (the push has the same rule, tests/test_audit_loop_17_0128_sql.py)", () => {
  const r = healStory("fix", false), rec = parseBook(r.kb_book, r.run).reconciled!, now = Date.parse(r.now), bad = ["x", [], {}, true, "5", ["x"]];
  const e = r.events.find((x) => x.type === "ledger_mismatch")!, acc = r.events.find((x) => x.type === "command_accept_reconcile")!;
  const says = (x: typeof e, p: object) => { const evs = r.events.map((y) => (y === x ? { ...x, payload: { ...x.payload, ...p } } : y)), close = x === e ? evs.find((y) => y.ts === e.ts && y.type === e.type)! : e;
    return [causeText(close as never, { events: evs as never })?.text ?? null, booksCleared(rec, r.beat, evs as never, now, r.run)]; };
  expect(says(e, {})).toEqual(["Books differ from the broker by what you accepted", true]);
  for (const v of bad) {
    for (const [x, p] of [[e, { cash_diff: v }], [acc, { shown: v }], [acc, { shown: [{ kind: "cash", symbol: null, offset: v }] }]] as const) expect(says(x, p), JSON.stringify(p)).toEqual([null, false]);
    if (JSON.stringify(v) !== "{}") expect(says(e, { positions: v }), JSON.stringify(v)).toEqual([null, false]);
    expect(says(e, { positions: { KO: { ledger: 6, broker: v } } })[0]).toBeNull();
  }
  // an event after the accept: it ends it when it names it, or when it may be about it
  const counts = (type: string, payload: object) => acceptedAt(e as never, [...r.events, { ...acc, type, ts: "2026-12-16T14:31:07+00:00", payload }] as never)("cash ", -40);
  const other = [{ kind: "quantity", symbol: "KO" }], open = [[], other, [{ kind: "cash", symbol: "KO" }]], over = ["x", {}, true, ["x"], [null], [{ kind: 5 }], [{ kind: [] }], [{ kind: "cash", symbol: {} }], [{ kind: "cash", symbol: null }], [...other, 7]];
  for (const type of ["reconcile_expired", "reconcile_blocked"]) {
    for (const diffs of open) expect(counts(type, { diffs }), `${type} ${JSON.stringify(diffs)}`).toBe(true);
    for (const diffs of over) expect(counts(type, { diffs }), `${type} ${JSON.stringify(diffs)}`).toBe(false);
  }
  expect(counts("reconcile_expired", {})).toBe(false); expect(counts("reconcile_expired", { offsets: "x" })).toBe(false); expect(counts("reconcile_expired", { offsets: other })).toBe(true);
  expect(counts("reconcile_blocked", {})).toBe(true); expect(counts("session_start", { diffs: over[8] })).toBe(true);
});

const seeds = (x: ReturnType<typeof facts>) => [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] as never;
const logOf = (type: string) => [...document.querySelectorAll(`[aria-label='Operations log'] td[title='code: ${type}']`)].map((e) => (e.textContent ?? "").trim());
it.each([["stop_split", "Wed 1 Mar 2023"], ["stop_unseen", "Thu 2 Mar 2023"]] as const)("R17-QA-3: a stop that could not be judged two evenings in a row needs the owner (%s)", async (name, on) => {
  const r = withAlarm(raw17("split-fixed", "fix"), name), x = facts(r);
  expect(digest(Date.parse(r.now) - 7_200_000, r.events, [], r.run, [], r.beat.detail).lines.map((l) => [l.tone, l.text, l.to])).toContainEqual(["red", `${UNJUDGED} (KO)`, "/safety"]);
  await mount(<Safety />, { ctx: x.ctx, seeds: seeds(x) }); await settle();
  expect(page()).toMatch(/^\s*Safety\s*Heads up\s*A stop loss or take profit could not be checked\./);  // not "All good"
  expect(page()).toContain(`A stop loss or take profit could not be checked KO · evening of ${on} · needs you`);
  expect(logOf("stop_not_judged")).toEqual([`${UNJUDGED} (KO)`]);
  await press(/^\s*A stop loss or take profit could not be checked/);
  for (const t of ["kaibo sold nothing on a guess. It tries again every evening.", "look at the price of KO yourself", "Sell everything: it sells all stocks and ends the run", `KO, ${on}, Trend momentum: `]) expect(page()).toContain(t);
});
it("R17-QA-3: the row goes with the stock and the run, and a payload that cannot be read still speaks", () => {
  const r = withAlarm(raw17("split-fixed", "fix"), "stop_split"), x = facts(r), of = (o: object) => alarmFacts({ events: r.events as never, run: x.run, stops: x.f.stops, ...o } as never).map((f) => f.text);
  expect(of({})).toEqual(["KO · evening of Wed 1 Mar 2023"]);
  expect(of({ stops: { ...x.f.stops, byDesign: x.f.stops.byDesign.filter((s: string) => s !== "KO") } })).toEqual([]);  // sold
  expect(of({ stops: { ...x.f.stops, known: false, byDesign: [] } })).toHaveLength(1);                                    // the book was not read
  expect(of({ run: { ...x.run, status: "stopped" } })).toEqual([]); expect(of({ run: { ...x.run, id: 99 } })).toEqual([]);
  for (const payload of [{}, { stocks: "x" }, { stocks: ["KO"] }, { stocks: {} }, null]) {
    const e = { type: "stop_not_judged", ts: r.now, run_id: r.run, payload };
    expect(of({ events: [e] })[0]).toMatch(/^A stock · evening of /); expect(eventText(e as never)).toBe(UNJUDGED);
  }
  for (const payload of [{}, { ledger_shares: "x", why: 5 }, { ledger_shares: { KO: "x" } }, null]) expect(of({ events: [{ type: "run_ended_unchecked", ts: r.now, run_id: r.run, payload }] })).toHaveLength(1);
});
it.each([["unread", "Still in its books: 23 B."], ["booking_failed", "Still in its books: 23 B."], ["spin", ""]] as const)("R17-QA-3: a run that ended unchecked is said on its own run (%s)", async (name, left) => {
  const r = withAlarm(raw17("split-fixed", "fix"), name), x = facts(r), ended = { ...x.run, status: "stopped" as const }, line = "A run ended before a merger or spin-off could be checked";
  const said = (run: number) => digest(Date.parse(r.now) - 7_200_000, r.events, [], run, [], r.beat.detail).lines.map((l) => `${l.tone} ${l.text}`);
  expect(said(r.run)).toContain(`red ${UNCHECKED}`); expect(said(99)).not.toContain(`red ${UNCHECKED}`);
  await mount(<Safety />, { ctx: { ...x.ctx, run: ended }, seeds: seeds(x) }); await settle();
  expect(page()).toMatch(new RegExp(`^\\s*Safety\\s*Run ended[\\s\\S]*${line}\\s*This run, .* · needs you`)); expect(logOf("run_ended_unchecked")).toEqual([UNCHECKED]);
  await press(new RegExp(`^\\s*${line}`));
  expect(page()).toContain("compare the shares and the cash in the Alpaca paper account with this run, and sell there what is left of it."); if (left) expect(page()).toContain(left); else expect(page()).not.toContain("Still in its books");
  await unmount();
  // a new run is in progress: Safety is about that one, and says it only while the other pages show the run that ended (its notification does)
  const next = { ...x.run, id: 99 };
  await mount(<Safety />, { ctx: { ...x.ctx, run: next, viewed: ended }, seeds: seeds(x) }); await settle(); expect(page()).toMatch(new RegExp(`${line}\\s*The run the other pages show`)); await unmount();
  await mount(<Safety />, { ctx: { ...x.ctx, run: next }, seeds: seeds(x) }); await settle(); expect(page().split("Operations log")[0]).not.toContain(line);
});
it("R17-QA-3: a dividend the paper account never pays is a calm line of the log", () => {
  const evs = alarmRows("dividend"); expect(evs).toHaveLength(2);
  expect(evs.map((e) => eventText(e as never))).toEqual([UNPAID, UNPAID]); expect(digest(0, evs, [], 7).lines).toEqual([]);
});
