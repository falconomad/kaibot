// @vitest-environment jsdom
// Audit loop, round 5 (the phones': apps/mobile/src/__tests__/auditloop5.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { heldBook, parseBook, parseSeries } from "./lib/book";
import { liveBook } from "./lib/marks";
import { runDay } from "./lib/runday";
import { meterLimits } from "./lib/endline";
import { heroFacts } from "./lib/safetycards";
import { levelsView } from "./lib/settingsview";
import { decideWord } from "./lib/rule";
import { nextClose } from "./lib/portfolioview";
import { shellFacts } from "./lib/shellstate";
import { holding, soldSince } from "./lib/startover";
import { holdingsLine } from "./lib/stopfacts";
import { endLine } from "./lib/stopwords";
import { lineText } from "./lib/multiday";
import { LimitMeters } from "./components/LimitMeters";
import { Live, loadLow } from "./pages/Home";
import { Positions } from "./pages/Positions";
import { Results } from "./pages/Results";
import { Rules } from "./pages/Rules";
import { SavedRule } from "./profiles/builder/SavedRule";
import builderCaps from "../../mobile/tools/shots/builder_caps.json";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { tradingLine, tradingState } from "./lib/tradingstate";

const db = vi.hoisted(() => ({ answers: {} as Record<string, unknown> }));
vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async (fn: string) => db.answers[fn] ?? null }));
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ rules: [], budget: null, menu: null, lists: [], max_rules: 50 }), tickerLists: async () => null } }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); db.answers = {}; });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

// the auditor's run (round 5, f-flat2): five stocks at the close of Wed 16 Dec, all sold on Thu 17 Dec by 11:16 ET
const HELD: [string, number, number, number][] = [["NVDA", 3, 148.74, 162.36], ["KO", 6, 71.46, 71.04], ["GOOGL", 2, 210.27, 211.96], ["AMZN", 2, 190.45, 182.88], ["V", 1, 277.88, 279.08]];
const BOOK = parseBook({ run_id: 7, session: "2026-12-16", mtm: { ts: "2026-12-16T21:05:00Z", at_close: true, cash: 8020.99, invested: 1982.04, equity: 10_003.03, equity_reported: 10_003.03, start_equity: 10_000, prev_close_equity: 10_003.92, dividends_to_date: 0 },
  positions: HELD.map(([symbol, qty, avg_cost, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost, mark, last: mark, opened_session: "2026-12-09", dividends: 0, stop: null, exit: "target_list" })),
  exposure: { gross: 0.198, by_rule: [] }, reconciled: { ok: true, ts: "2026-12-16T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const SERIES = parseSeries([{ session: "2026-12-15", close_equity: 10_003.92, marked: true }, { session: "2026-12-16", close_equity: 10_003.03, marked: true }]);
const run = (over: object = {}) => paperRun({ id: 7, amount_usd: 10_000, level: "balanced", started_on: "2026-11-16", status: "stopped", ended_on: "2026-12-17", end_reason: "stopped by user", ...over });
const row = (left: string[], equity = 10_003.3, ts = "2026-12-17T16:16:00Z") => ({ ts, cash: equity, positions: {}, equity_venue: equity, equity_shadow: equity, multi_day: { v: 1, cash_ledger: equity, settling: [],
  invested: HELD.filter(([s]) => left.includes(s)).reduce((a, [, q, , m]) => a + q * m, 0), positions: HELD.filter(([s]) => left.includes(s)).map(([symbol, qty, avg_cost, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost, mark })) } });
const over = (left: string[], r = run(), l = row(left)): Overview => ({ ...emptyOverview(r), ledger: l });
const link = { offline: false, dbDown: false, since: null };
const draw = async (el: React.ReactElement, o: Overview, path = "/") => {
  await loadLow();
  await mount(el, { ctx: ctxFor(o.run, { overview: o }), path, route: path.split("?")[0], seeds: [{ key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: SERIES }, { key: ["trades", 7, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", 7, 50], data: { rows: [] } }] });
  await settle();
};

it.each([["the same day", "2026-12-17T17:31:00Z", "sold today; the result is booked after the close.", "today"],
  ["with the Mac off since then", "2026-12-20T17:44:00Z", "sold on Thu 17 Dec; the result shows once that day's close is booked.", "on Thu 17 Dec"]])("R5-APP-1: everything was sold, %s: Home, Portfolio and the header say so, with one pot", async (_n, now, words, day) => {
  at(now);
  const o = over([]);
  await draw(<Live />, o);
  expect(page()).toContain("$10,003.30"); expect(page()).toContain(`+$0.27 ${day}`); expect(page()).toContain("0% invested, 100% cash");
  expect(page()).toContain("No stocks now"); expect(page()).toContain(`Every stock was ${words}`); expect(page()).not.toMatch(/Holding \d|NVIDIA|20% invested/);
  await draw(<Positions />, o, "/positions");
  expect(page()).toMatch(/Portfolio0 open(?! at)/); expect(page()).toContain(`No stocks now. Every stock was ${words}`); expect(page()).not.toMatch(/5 open|\$1,982\.04|NVIDIA|Largest/);
  await draw(<Positions />, o, "/positions?show=closed");
  expect(page()).toContain(`Every stock was ${words}`); expect(page()).not.toContain("No trades in this run yet");
  const f = shellFacts({ run: o.run, o, book: BOOK, link, stored: false, failed: false });
  expect(f.dd).toBe(0); expect(f.stops.n).toBe(0); expect(holdingsLine(f.stops)).toBe("It holds no stocks now.");
  expect(runDay(o.run, o, BOOK, SERIES)).toEqual({ usd: expect.closeTo(0.27, 6), label: day });
});

it("R5-APP-1: a stock of several was sold: the others stay, priced by one source, and Portfolio names what is gone", async () => {
  at("2026-12-17T17:31:00Z");
  const o = over(["NVDA", "KO", "GOOGL", "AMZN"], run({ status: "running", ended_on: null, end_reason: null }));
  await draw(<Live />, o); expect(page()).toContain("Holding 4");
  await draw(<Positions />, o, "/positions");
  expect(page()).toContain("4 open · $1,703.00 invested"); expect(page()).toContain("V was sold today; the result is booked after the close.");
  // the prices' own list is the last close's: it must not count the sold stock again
  const by = Object.fromEntries(HELD.map(([s, qty, , price]) => [s, { qty, price: price * 2, prevClose: price }]));
  expect(liveBook(heldBook(BOOK, o.ledger), { at: Date.now(), by }, o)).toBeNull();
});

it("R5-APP-1: the book stands as it is without a newer row of the engine, or one that can't be read", () => {
  at("2026-12-17T17:31:00Z");
  for (const l of [null, row([], 1, "2026-12-16T20:59:00Z"), { ...row([]), multi_day: undefined }, { ...row([]), multi_day: { v: 2 } }, row(HELD.map(([s]) => s))]) expect(heldBook(BOOK, l)).toBe(BOOK);
  const sold = heldBook(BOOK, row([]));
  expect(heldBook(sold, row([]))).toBe(sold);
  expect(holding(sold)).toEqual({ stocks: 0, invested: 0, pot: 10_003.3 });
  expect(soldSince(heldBook(BOOK, row(["V"])))).toBe("4 stocks were sold today; the result is booked after the close.");
  expect(soldSince(heldBook(BOOK, row(["V", "KO", "AMZN"])))).toBe("NVDA and GOOGL were sold today; the result is booked after the close.");
});

// the auditor's run (round 5, e-kill and e-after): a run that ends at 5% below its peak, and the line was hit on Wed 16 Dec
const KILLED = "Experiment ended: the pot fell 7.7% from its peak (stop line 5%); its shares are sold and the rule buys nothing more";
const ON = run({ status: "running", ended_on: null, end_reason: null });
const overLine = (ts: string, more: object = {}): Overview => ({ ...emptyOverview(ON), ledger: row([], 9071.86, ts), heartbeat: [{ process: "engine", ts, detail: { state: "managing", lease: "ok", account_clean: true, trading_state: "active", entry_block: null, entry_block_why: null,
  multi_day: { book: "ended", rules: {}, book_line: { run_id: 7, equity: 9071.86, peak: 9828.6, drawdown_pct: 7.7, end_pct: 5, ended: true } } } }], ...more } as unknown as Overview);
const EMPTY = { ...BOOK, positions: [], session: "2026-12-16", invested: 0, cash: 9071.86, equity: 9071.86, equityReported: 9071.86 } as typeof BOOK;

it("R5-APP-2: the reason in the header and on Safety is never cut inside a sentence", () => {
  const now = Date.parse("2026-12-16T16:16:00Z"), o = overLine("2026-12-16T16:15:55Z", { halts_today: [{ ts: "2026-12-16T15:31:00Z", kind: "book_drawdown", reason: "book drawdown 7.7% from the peak, at the book end of 5%", run_id: 7, payload: null }] });
  expect(tradingLine(tradingState(ON, o, undefined, now))).toBe("Selling only \u2014 halt: Experiment ended: the pot fell 7.7% from its peak (stop line 5%)");
  expect(tradingState({ ...ON, status: "ended", end_reason: KILLED }, o, undefined, now).reason).toBe("Experiment ended: the pot fell 7.7% from its peak (stop line 5%)");
  expect(tradingState({ ...ON, status: "ended", end_reason: "x".repeat(200) }, o, undefined, now).reason).toBe(`${"x".repeat(79)}\u2026`);
});

it("R5-APP-2: after the end line was passed nothing is \"close to\" it, no stock is promised, no decision is awaited", async () => {
  at("2026-12-17T17:31:00Z");
  const o = overLine("2026-12-17T17:30:50Z"), f = shellFacts({ run: ON, o, book: EMPTY, link, stored: false, failed: false });
  expect(f.risk.items).toEqual(["The pot passed its end line (5% below its peak): kaibo buys again only in a new run"]); expect(f.risk.severity).toBe("warn");
  const gone = structuredClone(o); (gone.heartbeat[0].detail as { multi_day: object }).multi_day = { ...(gone.heartbeat[0].detail as { multi_day: object }).multi_day, retired: ["trend_momentum"] }; // the level's own line: no new run switches the rule on again
  expect(shellFacts({ run: ON, o: gone, book: EMPTY, link, stored: false, failed: false }).risk.items).toEqual(["The pot passed its end line (5% below its peak): kaibo buys nothing more in this run"]);
  expect(heroFacts({ run: ON, chip: f.chip, beat: o.heartbeat[0], lost: false, tone: "green" })[1].value).toBe("None");
  const seeds = [{ key: ["book", 7], data: EMPTY }, { key: ["equity_series", 7], data: SERIES }, { key: ["trades", 7, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", 7, 50], data: { rows: [] } }];
  await loadLow();
  await mount(<Live />, { ctx: ctxFor(ON, { overview: o }), seeds }); await settle();
  expect(page()).toContain("No stocks at the last close"); expect(page()).not.toContain("Stocks bought since then");
  await mount(<Positions />, { ctx: ctxFor(ON, { overview: o }), path: "/positions", route: "/positions", seeds }); await settle();
  expect(page()).toContain("kaibo ended this rule."); expect(page()).not.toContain("Stocks bought since then");
});

it("R5-APP-2: Rules and the rule's own page say that it ended", async () => {
  const mine = { id: 2, name: "Short leash", kind: "custom", version: 1, active_run_id: 7, nets_off: [], market_filter_off: false, settings: {}, effective: { level: "balanced" }, created_at: "2026-12-04T17:00:00Z", updated_at: "2026-12-04T17:00:00Z", versions: [] };
  db.answers = { kb_profile_list: [mine], kb_profile_get: mine, kb_profile_capabilities: builderCaps, kb_side_run_list: [], kb_profile_trials: [] };
  const o = overLine(new Date().toISOString());
  await mount(<Rules />, { ctx: ctxFor(ON, { overview: o }) }); await settle(); await settle();
  expect(page()).toContain("Ended at its end line · version 1"); expect(page()).not.toContain("Running on paper");
  await mount(<Rules />, { ctx: ctxFor(run({ id: 5 }), { overview: o }) }); await settle(); await settle(); // an older run on the screen
  expect(document.querySelector('[aria-label="Current rule"]')?.textContent).toMatch(/^Ended/);
  await mount(<SavedRule />, { ctx: ctxFor(ON, { overview: o }), path: "/profiles/custom/2", route: "/profiles/custom/:id" }); await settle(); await settle();
  expect(page()).toContain("Ended at its end line · version 1"); expect(page()).not.toContain("Running on paper");
});

// the auditor's Custom runs (round 5, c-fall and e): the end line switched off (the engine then reports 100), or set to 5%
const own = (end: number) => ({ ...emptyOverview(ON), ledger: null, heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "managing", lease: "ok", account_clean: true, trading_state: "active", entry_block: null, entry_block_why: null,
  experiments: [{ strategy: "trend_momentum", experiment: true, level: "balanced", max_exposure_pct: 60, retire_drawdown_pct: 21 }], multi_day: { book: "open", rules: { trend_momentum: { retired: false, exit: "target_list" } }, book_line: { run_id: 7, equity: 9831.79, peak: 10_022.1, drawdown_pct: 1.9, end_pct: end, ended: false } } } }] } as unknown as Overview);

it("R5-APP-3: Levels keeps each level's own end line, and names the run's own apart", () => {
  const view = (end: number) => { const v = levelsView(ON, "balanced", own(end).heartbeat); return [v.levels.find((l) => l.key === "balanced")!.rows.at(-1)![1], v.now]; };
  expect(view(100)).toEqual(["21% below peak", "This run now: 1.9% below its peak. No fall from its peak ends this rule: that limit is off (kaibo's own figure)."]);
  expect(view(5)).toEqual(["21% below peak", "This run now: 1.9% below its peak, ends at 5% below its peak (kaibo's own figure)."]);
  expect(levelsView(ON, "balanced", overLine(new Date().toISOString()).heartbeat).now).toBe("This run now: 7.7% below its peak; it passed its end line of 5% (kaibo's own figure).");
});

it("R5-APP-3: an end line that is switched off is never \"100% below its peak\": Portfolio, Results, Home and Safety", async () => {
  const o = own(100), off = "No fall from its peak ends this rule: that limit is off.", l = { equity: 9831.79, peak: 10_022.1, drawdownPct: 1.9, endPct: 100, ended: false, peakTs: null };
  expect(lineText(l)).toBe(`The pot is 1.9% below its peak. ${off}`); expect(lineText({ ...l, endPct: 5 })).toBe("The pot is 1.9% below its peak. kaibo ends this rule if it falls 5% below its peak.");
  const stops = (x: Overview) => endLine(shellFacts({ run: ON, o: x, book: BOOK, link, stored: false, failed: false }).stops);
  expect(stops(o)).toBe(off); expect(stops(own(5))).toBe("The book as a whole has an end rule instead: if it falls 5% from its peak, kaibo sells all of it and buys no more in this run.");
  const meters = { dayPct: 0, dd: 1.9, replay: false, limits: meterLimits(o, ON, 1.9) };
  await mount(<LimitMeters meters={meters} />, {}); expect(page()).toContain("1.9% below peak"); expect(page()).not.toContain("100%");
  const seeds = [{ key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: SERIES }, { key: ["trades", 7, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", 7, 50], data: { rows: [] } }, { key: ["md-sold", 7, 200], data: { rows: [] } }];
  for (const [el, has] of [[<Results />, "End lineOff"], [<Positions />, off], [<Live />, "Below peak"]] as const) {
    await loadLow(); await mount(el, { ctx: ctxFor(ON, { overview: o, meters }), seeds }); await settle();
    expect(document.body.innerHTML).not.toContain("ends at 100%"); expect(page()).toContain(has); expect(page()).not.toMatch(/100% below|(ends|falls|Ends|at) ?100%/);
  }
});

it("round 5, small remarks: one share, the decision's day once it is past, and a daily stop that ends by itself", () => {
  const sell = (now: number, target: number) => nextClose([{ symbol: "V", action: "sell", sharesNow: now, sharesTarget: target, why: null, state: "planned", rule: "trend_momentum", fillsAt: null } as never]).rows[0].line;
  expect([sell(1, 0), sell(2, 0), sell(3, 2)]).toEqual(["Sell all 1 share", "Sell all 2 shares", "Sell 1 share"]);
  const next = { decide: "2026-12-15", send: "2026-12-16" }, say = (iso: string, state?: string) => decideWord(next, Date.parse(iso), { rules: { trend_momentum: { standing: { state, fill_session: "2026-12-16" } } } });
  expect(say("2026-12-15T20:59:00Z")).toBe("kaibo decides"); expect(say("2026-12-15T21:01:00Z")).toBe("kaibo decides once the prices are in"); expect(say("2026-12-16T15:00:00Z", "due")).toBe("kaibo decided");
  const now = Date.parse("2026-12-16T16:16:00Z"), stop = (more: object) => tradingState(ON, overLine("2026-12-16T16:15:55Z", more), undefined, now);
  expect(stop({ halts_today: [{ ts: "2026-12-16T15:31:00Z", kind: "daily_stop", reason: "day -2%", run_id: 7, payload: null }] })).toMatchObject({ tone: "red", needsYou: false });
  expect(stop({ halts_today: [{ ts: "2026-12-16T15:31:00Z", kind: "drift", reason: "x", run_id: 7, payload: null }] })).toMatchObject({ tone: "red", needsYou: true });
});
