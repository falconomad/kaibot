// @vitest-environment jsdom
// Audit loop, round 18 (the phones': apps/mobile/src/__tests__/auditloop18.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { parseTold } from "./lib/accountread";
import { parseBook } from "./lib/book";
import { digest } from "./lib/sincelast";
import { homeFacts } from "./lib/statusrows";
import { shellFacts } from "./lib/shellstate";
import { serverNow } from "./lib/serverclock";
import { tradingState } from "./lib/tradingstate";
import SinceLastLook from "./components/SinceLastLook";
import { Health as Safety } from "./pages/Safety";
import { Positions } from "./pages/Positions";
import { Rule } from "./pages/Rule";
import { acceptable, closeState, reconLine, reconcileFrom, shownOf } from "./lib/reconcile";
import { causeText } from "./lib/eventcause";
import { holdingFacts, soldLine } from "./lib/portfolioview";
import { weekSentence } from "./lib/results";
import { RECON_WORDS } from "./lib/useReconcile";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { healthOf } from "./testkit.auditloop16";
import { ENGINES, type Raw17, bookLines, both, raw17, reenableOf, runOf } from "./testkit.auditloop17";
import { CLOSE_ROW, CLOSE_SHEET, LONG, OPEN, OVER, PASSED, THEN, TOOK, going, raw18, without } from "./testkit.auditloop18";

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
  const run = paperRun(runOf(r)), h = healthOf(r) as never as { events: never[]; heartbeat: never[]; halts: { session: string }[] };
  const o = { ...emptyOverview(run), heartbeat: h.heartbeat, halts_today: h.halts.filter((x) => x.session === r.now.slice(0, 10)), pending_commands: [] } as unknown as Overview, book = parseBook(r.kb_book, r.run);
  const f = shellFacts({ run, o, book, events: h.events, link, stored: false, failed: false });
  const home = homeFacts({ run, overview: o, risk: f.risk, engineLive: f.chip.live, engine: f.chip, book, events: h.events } as never);
  return { run, h, o, f, book, home, ts: tradingState(run, o, h.events, serverNow()), ctx: ctxFor(run, { overview: o, red: f.red, risk: f.risk, close: f.close, stops: f.stops, link }) };
}
const draw = async (x: ReturnType<typeof facts>, page = <Safety />) => { await mount(page, { ctx: x.ctx, seeds: [{ key: ["health"], data: x.h }, { key: ["book", x.run.id], data: x.book }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] }); await settle(); };
const press = async (name: RegExp) => { await act(async () => { ([...document.querySelectorAll("button")].find((b) => name.test(b.textContent ?? "")) as HTMLElement).click(); }); await settle(); };
const DISAGREE = /books and the broker disagree/;

it.each(both(LONG))("R18-APP-1: what the owner accepted is no alarm: %s (%s %s)", async (_what, name, engine) => {
  const r = raw18(name, engine), x = facts(r), since = Date.parse(r.now) - 22 * 3_600_000;
  expect(r.events.some((e) => e.type === "command_accept_reconcile" || e.ts < "2026-12-16T16:16")).toBe(false);  // the accept is out of the list
  expect(x.book.reconciled).toMatchObject({ ok: false, diffs: [] });  // the last close did find it again
  expect(x.f.red).toEqual([]); expect(x.home.some((h) => h.key === "book")).toBe(false);
  await draw(x); expect(page()).toMatch(/^\s*Safety\s*Running/); expect(page()).toContain("They match"); expect(page()).not.toMatch(DISAGREE); await unmount();
  await draw(x, <Positions />); expect(page()).not.toContain("Cash differs"); await unmount();
  // "Since you last looked": from the answers, and the card on Home
  const lines = bookLines(digest(since, r.events as never, [], r.run, [], r.beat.detail, x.book.reconciled?.told).lines);
  expect(lines.filter((l) => /Books/.test(l))).toEqual([expect.stringMatching(TOOK)]);
  localStorage.setItem(`kb.lastLook.${r.run}`, JSON.stringify({ at: since, prev: null }));
  const seeds = [{ key: ["health"], data: x.h }, { key: ["tape-since", r.run], data: [] }];
  await mount(<SinceLastLook run={x.run} />, { ctx: x.ctx, seeds }); await settle(); expect(page()).toContain("by what you accepted"); await unmount();
  // the book is not read yet: no line says that they differ
  localStorage.setItem(`kb.lastLook.${r.run}`, JSON.stringify({ at: since, prev: null }));
  await mount(<SinceLastLook run={x.run} />, { ctx: { ...x.ctx, close: undefined, filling: true }, seeds }); await settle(); expect(page()).not.toContain("differ");
});
it.each(both([["the Mac asleep that night", "2027-01-22T03:00:00+00:00"], ["off while the market is open", "2027-01-22T17:00:00+00:00"]] as const))("R18-APP-1: what the owner accepted is no alarm while kaibo is not running either: %s (%s %s)", async (_what, now, engine) => {
  const r = { ...raw18("accepted-long", engine), now }, x = facts(r), open = now.includes("T17"), text = () => JSON.stringify([x.f.red, x.home]);
  expect(x.f.close?.stands).toBe(false); expect(text()).not.toMatch(DISAGREE); expect(x.home.some((h) => h.key === "book")).toBe(false);
  // that it does not run is said all the same
  expect(x.f.chip.live).toBe(false); expect(x.f.dot).toBe(open ? "offline" : null); expect(x.home.find((h) => h.key === "off")).toMatchObject({ tone: open ? "warn" : "neutral" });
  await draw(x); expect(page()).not.toMatch(/disagree|difference at the last close|They differ|^\s*Safety\s*(Running|Halted)/); await unmount();
  await draw(x, <Positions />); expect(page()).not.toContain("Cash differs");
  // the engine's last word was that they differ, or it said nothing; or something is left: still an alarm
  const word = (reconcile: unknown) => facts({ ...r, beat: { ...r.beat, detail: { ...r.beat.detail, reconcile } } }).f.close?.stands;
  expect([{ ok: false, ts: r.beat.ts, diffs: [{ kind: "cash", symbol: null, offset: -900 }] }, undefined, null].map(word)).toEqual([true, true, true]);
  expect(facts(without(r, { ts: x.book.reconciled!.ts, at: r.beat.ts, left: { cash_diff: -300 }, known: false, accepted: [] })).f.close?.stands).toBe(true);
});
it.each(both(LONG))("R18-APP-1: a week away: every close since the accept is told the same: %s (%s %s)", (_what, name, engine) => {
  const r = raw18(name, engine), lines = (x: Raw17) => bookLines(digest(Date.parse(r.now) - 8 * 86_400_000, r.events as never, [], r.run, [], r.beat.detail, parseBook(x.kb_book, r.run).reconciled?.told).lines).filter((l) => /Books/.test(l));
  expect(lines(r)).toEqual([expect.stringMatching(TOOK)]); expect(lines(r)[0]).toMatch(/\([5-7] times\)/);
  expect(lines(without(r))).toEqual([expect.stringMatching(OPEN)]);
});
it.each(both(LONG.slice(0, 1)))("R18-APP-1: a database without 0129, and an answer that says nothing, speak as before: %s (%s %s)", (_what, name, engine) => {
  const r = raw18(name, engine), d = (r.kb_book as { reconciled: { difference: Record<string, unknown> } }).reconciled.difference;
  // absent, failed (null), not readable, of another close, and one with something left: an alarm each time
  for (const x of [without(r), without(r, null), without(r, "x"), without(r, []), without(r, { ...d, ts: 5 }), without(r, { ...d, ts: "2027-01-20T21:00:07+00:00" }),
    without(r, { ...d, left: { cash_diff: -337.33 } }), without(r, { ...d, left: undefined }), without(r, { ...d, known: true })]) expect(facts(x).f.red.some((t) => DISAGREE.test(t))).toBe(true);
  // the engine's own comparison that disagrees is never overruled
  const says = { ...r, beat: { ...r.beat, detail: { ...r.beat.detail, reconcile: { ok: false, ts: r.now, diffs: [{ kind: "cash", symbol: null, ledger_change: 0, broker_change: -900, offset: -900 }] } } } };
  expect(facts(says).f.close?.stands).toBe(true);
});
it("R18-APP-1: an accept speaks only for its own amount, stock and time", () => {
  const r = raw18("accepted-long", "fix"), told = parseBook(r.kb_book, r.run).reconciled!.told!, close = r.events.find((e) => e.type === "ledger_mismatch")!;
  const says = (e: object, t = told) => bookLines(digest(0, [{ ...close, ...e }] as never, [], r.run, [], undefined, t).lines);
  expect(says({})).toEqual([expect.stringMatching(TOOK)]);
  for (const e of [{ payload: { ...close.payload, cash_diff: -900 } }, { payload: { ...close.payload, positions: { KO: { ledger: 5, broker: 4 } } } }, { ts: "2026-12-16T15:00:00+00:00" }, { ts: "2027-01-22T21:00:07+00:00" }]) expect(says(e)).toEqual([expect.stringMatching(OPEN)]);
  expect(parseTold({ ts: told.ts, at: told.at, left: null, known: false, accepted: [null, 3, { kind: "cash", symbol: null, offset: "x", since: told.at }, { kind: "cash", offset: 1 }] })).toEqual({ ts: told.ts, at: told.at, clear: true, accepted: [] });
});
it.each(both(OVER))("R18-APP-2: a run whose book ended buys again only in a new run: %s (%s %s %s)", async (_what, name, retired, engine) => {
  const r = going(raw18(name, engine)), md = r.beat.detail.multi_day as Record<string, unknown>, x = facts(r);
  expect(md.book).toBe("ended"); expect(md.book_line).toBeUndefined();  // what the engine says after a start
  expect(x.f.risk).toMatchObject({ severity: "warn", items: [PASSED(retired)], red: [] }); expect(x.f.limits).toMatchObject({ over: true, runDd: 21 });
  // the same check-in while another run is on the screen says nothing of that one
  const other = facts({ ...r, run: r.run + 1, beat: { ...r.beat, detail: { ...r.beat.detail, run_id: r.run } } }); expect(other.f.risk.items).not.toContain(PASSED(retired)); at(r.now);
  await draw(x); expect(page()).toContain(PASSED(retired)); expect(page()).not.toContain("Close to the pot's end line");
  if (retired) {
    await press(/^\s*This run buys nothing/); expect(page()).toContain(`${reenableOf(r)}${THEN}Take the line out again afterwards.`);
    const ended = x.home.find((h) => h.key === "ended")!; expect(ended.more).toBe("no run buys until you switch it back on, then start a new one"); expect(JSON.stringify(ended.body)).toContain(THEN);
  }
  await unmount(); await draw(x, <Rule />);
  expect(page()).toContain(retired ? `Safety has the line to add. ${THEN}` : "Start a new paper run in Settings"); expect(page()).toContain("Ended at its end line");
});
it.each(both([["the run whose book ended", "retired-old", true], ["a new run on the retired rule: the line alone is enough", "retired-new", false]] as const))("R18-APP-2: only the ended run needs the last step: %s (%s %s %s)", async (_what, name, step, engine) => {
  const r = going(raw17(name, engine)), x = facts(r);
  await draw(x); await press(/^\s*This run buys nothing/); expect(page()).toContain(reenableOf(r)); expect(page().includes(THEN)).toBe(step); await unmount();
  await draw(x, <Rule />); expect(page()).toContain("Safety has the line to add."); expect(page().includes(THEN)).toBe(step);
});
const NIGHT = ["first-evening"].map((n) => ["the evening", n] as const), RECORDS = /^\s*Records and broker/;
it.each(both(NIGHT).flatMap((c) => [[...c, "0129"], [...c, "0128"]] as const))("R18-APP-3: until kaibo compares again, the close's difference is what Safety says: %s (%s %s, database %s)", async (_what, name, engine, db) => {
  const r = db === "0129" ? raw18(name, engine) : without(raw18(name, engine)), x = facts(r);
  expect(reconcileFrom(r.beat.detail)).toMatchObject({ ok: true }); expect(x.f.red.some((t) => DISAGREE.test(t))).toBe(true);
  await draw(x); expect(page()).toContain(CLOSE_ROW); expect(page()).toContain("They differ"); expect(page()).not.toContain("They match");
  await press(RECORDS); for (const t of CLOSE_SHEET) expect(page()).toContain(t);
  expect(page()).not.toMatch(/account agree|Nothing to do|new buys are stopped|Accept the difference|within the hour|If you accept now/);
  const body = JSON.stringify(x.home.find((h) => h.key === "book")!.body); expect(body).toContain("compares them again at the next session start"); expect(body).not.toContain("Buying stops until");
});
it.each(both([["the next day", "first-evening-day"]] as const))("R18-APP-3: the engine's own comparison is the newer one: %s (%s %s)", async (_what, name, engine) => {
  const x = facts(raw18(name, engine)); await draw(x); expect(page()).toContain("1 difference · new buys stopped"); expect(page()).not.toContain("at the last close · compared");
  await press(RECORDS); expect(page()).toContain("Accept the difference"); expect(JSON.stringify(x.home.find((h) => h.key === "book")!.body)).toContain("Buying stops until the two match again");
});
it("R18-APP-3: which of the close's differences are named", () => {
  const own = reconcileFrom({ reconcile: { ok: true, ts: "2026-12-17T14:31:07Z" } })!, ts = "2026-12-17T21:00:07Z", told = (left: unknown) => ({ ts, at: ts, clear: false, left, accepted: [] });
  const rec = { ok: false, ts, cashDiff: -40 as number | null, diffs: [{ symbol: "KO", ledger: 5, broker: 4 }, { symbol: "PG", ledger: 2, broker: null }] }, of = (r: object, more = {}) => closeState({ ...own, ...more }, { rec: { ...rec, ...r }, stands: true })?.diffs.map((d) => [d.kind, d.symbol, d.offset]);
  expect(of({})).toEqual([["quantity", "KO", -1], ["quantity", "PG", null], ["cash", null, -40]]);
  expect(of({ told: told({ cash_diff: null, positions: { KO: {} } }) })).toEqual([["quantity", "KO", -1]]);  // the cash was accepted
  expect(of({ cashDiff: 0.4 })).toEqual([["quantity", "KO", -1], ["quantity", "PG", null]]);
  expect(of({ cashDiff: null, diffs: [] })).toEqual([["unknown", null, null]]);  // never a match, and no number that is not there
  expect(of({}, { ok: false })).toBeUndefined(); expect(of({}, { ts: "2026-12-18T14:31:07Z" })).toBeUndefined();
  expect(closeState(own, { rec, stands: false })).toBeNull(); expect(closeState(null, { rec, stands: true })).toBeNull(); expect(closeState(own, null)).toBeNull();
});
it("R18-APP-3: cash counts only above what the engine lets pass, also where the database says what is left (its note keeps the cents of every close)", () => {
  const own = reconcileFrom({ reconcile: { ok: true, ts: "2026-12-17T14:31:07Z" } })!, ts = "2026-12-17T21:00:07Z", positions = { KO: { ledger: 5, broker: 4 } };
  const s = (cash: number, tolerance?: number) => closeState(own, { stands: true, rec: { ok: false, ts, cashDiff: cash, diffs: [{ symbol: "KO", ledger: 5, broker: 4 }],
    told: { ts, at: ts, clear: false, left: { ok: false, ts, positions, cash_diff: cash, ...(tolerance ? { tolerance } : {}) }, accepted: [] } } })!;
  for (const cash of [0, 0.4, -5]) { expect(s(cash, 5).diffs.map((d) => [d.kind, d.offset])).toEqual([["quantity", -1]]); expect(reconLine(s(cash, 5))).toContain("1 difference at the last close"); }
  for (const cash of [5.01, -5.01]) expect(s(cash, 5).diffs.map((d) => [d.kind, d.offset])).toEqual([["quantity", -1], ["cash", cash]]);
  expect(s(0.4).diffs).toHaveLength(1); expect(s(1.01).diffs).toHaveLength(2);
});
it("R18-APP-3: a difference of a close is never offered to accept: the engine takes only what it found itself", () => {
  const s = closeState(reconcileFrom({ reconcile: { ok: true, ts: "2026-12-17T14:31:07Z" } }), { stands: true, rec: { ok: false, ts: "2026-12-17T21:00:07Z", cashDiff: 0, diffs: [{ symbol: "KO", ledger: 5, broker: 4 }] } })!;
  expect(shownOf(s)).toEqual([{ kind: "quantity", symbol: "KO", offset: -1 }]);  // its numbers are complete
  expect(acceptable(s)).toBe(false); expect(acceptable({ ...s, close: undefined })).toBe(true);
});
it.each(ENGINES)("R18 second person: cash that is explained beside a split the paper account has not applied stops no other buy (%s)", async (engine) => {
  // the engine's rows of a split; the cash of the close and what 0129 says of it are set by hand
  const r = raw17("split-night", engine), rec = (r.kb_book as { reconciled: { ts: string } }).reconciled, d = { ts: rec.ts, at: rec.ts, left: null, known: true, accepted: [] };
  const of = (cash_diff: number, difference?: unknown) => facts({ ...r, kb_book: { ...(r.kb_book as object), reconciled: { ...rec, cash_diff, ...(difference ? { difference } : {}) } } });
  for (const cash of [0.4, -300]) { const x = of(cash, d); expect(x.f.red).toEqual([]); expect(x.home.some((h) => h.key === "book")).toBe(false); }
  // another close, something left, or no such answer: as before
  for (const x of [undefined, { ...d, ts: "2026-12-08T21:00:07+00:00" }, { ...d, left: { cash_diff: -300 } }, { ...d, left: undefined }, { ...d, known: false }]) expect(of(-300, x).f.red.some((t) => DISAGREE.test(t))).toBe(true);
  await draw(of(-300, d)); expect(page()).toContain("One stock waits"); expect(page()).not.toMatch(/^\s*Safety\s*Halted|disagree/);
});
it("R18 remarks: a day, a stock and a wait are named as what they are", () => {
  const order = (symbol: string, side = "buy") => ({ symbol, side, pnl: null, stop: false }) as never;
  expect(weekSentence([order("NEE"), order("NEE")])).toBe("Bought NEE."); expect(weekSentence(["A", "B", "C", "D", "D"].map((s) => order(s)))).toBe("Bought 4 stocks.");
  const fill = (id: number) => ({ kind: "fill", id, ts: "2026-12-16T15:00:00Z", symbol: "NEE", side: "buy", qty: 1 }) as never;
  expect(digest(Date.parse("2026-12-16T00:00:00Z"), [], [fill(1), fill(2)], 3).lines.map((l) => l.text)).toEqual(["Bought NEE (2 fills)"]);
  expect(soldLine({ reason: null, days: 1, qty: 1, dividends: 0 } as never)).toContain("held 1 day ·"); expect(soldLine({ reason: null, days: 2, qty: 1, dividends: 0 } as never)).toContain("held 2 days ·");
  expect(holdingFacts({ symbol: "NEE" } as never, { days: 1, share: null }).held).toBe("1 day");
  // the engine's own reasons (engine/live_daily.py): only a wait for prices is one
  const wait = (why: string) => causeText({ type: "multi_day_waiting", ts: "2026-12-16T15:00:00Z", payload: { why } })?.text ?? null;
  expect(wait("not sent: the sale of 5 KO. A sale of an earlier session is still unread")).toBe("A sale was not sent again: very likely it was already made");
  expect(wait("open orders unreadable: buys wait (sales go out)")).toBe("Open orders could not be read at the send: buys wait, sales go out"); expect(wait("no bars for 2026-12-15")).toBeNull();
  expect(RECON_WORDS.how).toContain("at the close, and the shares through the day too");
});
