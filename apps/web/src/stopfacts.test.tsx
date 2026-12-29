// @vitest-environment jsdom
// Third audit, W-2 (P0, 28 Nov 2026): "Every holding has a safety stop at the broker" was on eleven screens while the
// broker held no order and every position's stop state was `none_by_design`.
//
// This file fails if any page says a holding has, keeps or gets back a stop order while the positions' stop state is
// `none_by_design`:
// 1. the words themselves (lib/stopfacts.ts), for every state of a book;
// 2. every page of the app (a11y/fixtures PAGES), mounted with a book shaped like the live one, every sheet opened;
// 3. the states that have a sentence of their own (a halt, the engine off, a skipped decision, a corporate action, a
//    damaged journal, the database out of reach, a paused run);
// 4. the source: no file but lib/stopfacts.ts may hold such a sentence, so a new screen cannot bring one back.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Route } from "react-router-dom";
import { activate, all, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { PAGES } from "./a11y/fixtures";
import { HaltSheetBody } from "./components/HaltChip";
import { HomeStatus } from "./components/StatusRows";
import { Shell, engineChip, loadTradingState } from "./components/Shell";
import { ErrorState } from "./components/States";
import { JournalSteps } from "./components/TradingState";
import type { Health as HealthResp, Heartbeat, Overview } from "./lib/api";
import { type Book, parseBook } from "./lib/book";
import { nextAction } from "./lib/nextaction";
import { UNKNOWN_STOPS, allByDesign, anyStop, holdingsLine, keepsStops, salesLine, stopFacts } from "./lib/stopfacts";
import { FAILSAFE_TEXT, FAILSAFE_NONE, endLine, stopSection } from "./lib/stopwords";
import { Health, SAFETY_NET_TEXT, WATCHDOG_TEXT } from "./pages/Safety";
import { HowItDecides } from "./pages/HowItDecides";
import { steps } from "./lib/helpwords";
import { Live, loadLow } from "./pages/Home";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun, render, text, type Seed } from "./pages/testkit";
import { RAW_BOOK } from "./pages/testkit-book";
await loadLow(); // Home's second file, as on a page that has settled

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
beforeAll(async () => { await loadTradingState(); });
beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

// ---------------------------------------------------------------- the book of 27 Nov 2026 (the audit's live read)

const HELD: [string, number, number, number][] = [["ABBV", 5, 286.16, 291.55], ["APA", 26, 45.54, 46.055], ["BBY", 23, 100.32, 104.13],
  ["BIIB", 11, 251.48, 263.68], ["PFE", 59, 28.07, 28.48], ["TMO", 4, 692.95, 682.21]];
const rawBook = (pos: (p: { rule: string; symbol: string; qty: number; avg_cost: number; mark: number }) => Record<string, unknown>) => ({
  run_id: 1, session: "2026-11-27",
  mtm: { ts: "2026-11-27T18:00:10Z", at_close: true, cash: 82848.94, invested: 12359.81, equity: 95208.75, equity_reported: 95208.75,
    start_equity: 95168.21, prev_close_equity: 95168.21, open_equity: null, dividends_to_date: 0 },
  positions: HELD.map(([symbol, qty, avg_cost, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost, last: mark, last_ts: "2026-11-27T18:00:00Z", mark,
    opened_session: "2026-11-18", dividends: 0, ...pos({ rule: "trend_momentum", symbol, qty, avg_cost, mark }) })),
  exposure: { gross: 0.1298, overnight: 0.1298, cap: null, by_rule: [{ rule: "trend_momentum", value: 12359.81, share: 0.1298 }], market_filter: [] },
  reconciled: { ok: true, ts: "2026-11-27T18:00:20Z", positions: {}, cash_diff: 0 },
});
/** As production says it: no stop, by design. */
const BY_DESIGN = parseBook(rawBook(() => ({ stop: null, stop_state: "none_by_design", exit: "target_list" })), 1);
/** The same holdings under a rule that rests a stop at the broker for each of them. */
const RESTING = parseBook(rawBook((p) => ({ rule: "swing_stop", stop: { price: Math.round(p.mark * 90) / 100, state: "resting" }, stop_state: "resting", exit: "broker_stop" })), 1);

const run = paperRun({ amount_usd: 95_000, level: "aggressive" });
const EXP = { strategy: "trend_momentum", evidence: "failed_gate_b", experiment: true, label: "Experiment: failed the ten-year test", real_money: false,
  level: "aggressive", max_exposure_pct: 100, retire_drawdown_pct: 27 };
const MD = { book: "open", exits: { trend_momentum: "target_list" }, rules: { trend_momentum: { retired: false, exit: "target_list", last_decision: "2026-11-24",
  standing: { state: "met", decided: "2026-11-24", fill_session: "2026-11-25", sent_on: "2026-11-25" } } } };
const beat = (detail: Record<string, unknown> = {}, ageS = 5, now = Date.now()): Heartbeat => ({ process: "engine", ts: new Date(now - ageS * 1000).toISOString(),
  detail: { state: "trading", lease: "ok", account_clean: true, host: "mac", trading_state: "active", entry_block: null, entry_block_why: null,
    experiments: [EXP], multi_day: MD, ...detail } as Heartbeat["detail"] });
const KINDS = { trend_momentum: "target_list" };
const STOPS = stopFacts(BY_DESIGN, KINDS, ["trend_momentum"], 27);
const NO_STOP = "It keeps no stop order at the broker for the 6 stocks it holds: the rule sells them by its list, at its weekly decision.";
/** The same sentence where nothing before it has named the app. */
const NO_STOP_NAMED = NO_STOP.replace(/^It /, "kaibo ");

// ---------------------------------------------------------------- what counts as the false claim

/** A sentence that says a holding has, keeps or gets back a stop order: the eleven texts the audit found and their
 *  kin. "No stop order", "none by design" and what a fail-safe would do if the engine went silent are not claims. */
const CLAIMS: RegExp[] = [
  // "... keep their stop at the broker", "Stops already at the broker stay there"; not "No safety stop at the broker
  // for GM" (one that is missing), nor Positions' "Safety stop at the broker: none by design"
  /(?<!\bno (?:safety )?)\bstops? at the broker\b(?! none by design)/i,
  /\bstops? (already )?at the broker stay\b|\bstops stay\b/i,
  /\bkeeps? (their|its|the) (safety )?stops?\b(?! line)/i,                // "its stocks keep their safety stops", "keeps the stops"
  /\bwith their (safety )?stops?\b/i,
  /\bsales,? (and )?(safety )?stops\b/i,                                  // "Sales and safety stops go on as usual"
  /\b(has|have) a (safety )?stop( order)?( waiting)? at the broker\b/i,   // "Each stock it holds has a stop order waiting at the broker"
  /\bEvery (holding|stock)[^.]{0,40} (safety )?stop\b/i,
  /\bstop( order)? stays there\b/i,
  /\bstop and target (rest|on every trade)\b/i,                           // a day trade's bracket, said of every trade
  /\bflattens at 15:55\b|\bcloses every paper position\b/i,               // the fail-safes before #120
];
const sentences = (t: string) => t.replace(/\s+/g, " ").split(/(?<=[.!?])\s+(?=[A-Z0-9"“(])/);
const claims = (t: string) => sentences(t).filter((s) => CLAIMS.some((re) => re.test(s)));

/** The eleven texts of the audit (W-2), word for word as main had them at b580907, and the related ones. */
const OLD = [
  "Each stock it holds has a stop order waiting at the broker. The stop stays there when the engine, the Mac or this dashboard is down.",
  "6. Every holding has a safety stop at the broker",
  "kaibo applies its limits by itself. Open trades keep their stop at the broker.",
  "Stocks already held stay held. Stops already at the broker stay there.",
  "Stops already at the broker stay there, and the watchdog keeps watching meanwhile.",
  "This is the database, not the engine. The engine runs on its own, and stops stay at the broker.",
  "Next: no new buys while the run is paused; stops stay at the broker",
  "This session's decision was skipped, so it bought and sold nothing new; its stocks keep their safety stops.",
  "It keeps the stocks it already holds, with their safety stops.",
  "Until they are in, it makes no new decision; sales and safety stops go on as usual.",
  "It keeps selling by its rule and keeps the stops.",
  "a safety net in the database cancels new buys and keeps the stops in place, even with the Mac off.",
  "Sales and stops go on.",
  "Broker-side stop and target on every trade, fresh quotes only",
  "separate process: cancels entries if the engine goes quiet, flattens at 15:55 ET",
  "Supabase closes every paper position by itself, even if your Mac is off.",
];

describe("the check itself", () => {
  it.each(OLD.map((t) => [t] as const))("finds the old text: %s", (t) => {
    expect(claims(t).length).toBeGreaterThan(0);
  });
  it("and passes what is true of a rule without stop orders", () => {
    for (const t of [NO_STOP, NO_STOP_NAMED, "Safety stop at the broker none by design: the rule sells by its list at a close", "Sales go on as usual.",
      "No safety stop at the broker for GM. kaibo places it again.", FAILSAFE_TEXT, FAILSAFE_NONE, WATCHDOG_TEXT, SAFETY_NET_TEXT, endLine(STOPS),
      "A language model never picks a stock, a price, a size, a stop or the moment to sell.", "Daily stop (flatten and halt) −3%",
      "Live prices are from one exchange (IEX). The stop line and P&L use confirmed closing marks.",
      "Broker-side stop and target on every day trade, fresh quotes only", "kaibo stops new buys. It keeps selling by its rule."])
      expect(claims(t), t).toEqual([]);
  });
});

// ---------------------------------------------------------------- 1. the words

describe("the words come from the positions' stop state", () => {
  it("every holding `none_by_design`: no stop order, the rule's own exit, the book's end rule", () => {
    expect(STOPS).toEqual({ known: true, n: 6, resting: [], rearming: [], missing: [], byDesign: ["ABBV", "APA", "BBY", "BIIB", "PFE", "TMO"],
      cadence: "weekly", ruleExit: "target_list", endPct: 27 });
    expect([allByDesign(STOPS), anyStop(STOPS)]).toEqual([true, false]);
    expect(holdingsLine(STOPS)).toBe(NO_STOP);
    expect(holdingsLine(STOPS, "kaibo")).toBe(NO_STOP_NAMED);
    expect(salesLine(STOPS)).toBe("Sales go on as usual.");
    expect(keepsStops(STOPS)).toBe("");
    expect(stopSection(STOPS)).toEqual({ h: "6. This rule keeps no stop order at the broker", p: [
      "kaibo keeps no stop order at the broker for the 6 stocks it holds now. That is how the rule is written: it sells a stock by its list, at its weekly decision, and not at a price.",
      "The book as a whole has an end rule instead: if it falls 27% from its peak, kaibo sells all of it and buys no more in this run."] });
  });
  it("the stop state alone decides: `none_by_design` rows with no word from the heartbeat, and a rule this page has never heard of", () => {
    const f = stopFacts(parseBook(rawBook(() => ({ rule: "brand_new_rule", stop: null, stop_state: "none_by_design" })), 1));
    expect([f.byDesign.length, f.resting.length, f.cadence, f.endPct]).toEqual([6, 0, null, null]);
    expect(holdingsLine(f)).toBe("It keeps no stop order at the broker for the 6 stocks it holds: the rule sells them by its list, at its next decision.");
    expect(endLine(f)).toBe("The book as a whole has an end rule instead: if it falls too far from its peak, kaibo sells all of it and buys no more in this run.");
    expect(claims(`${holdingsLine(f)} ${stopSection(f).h} ${stopSection(f).p.join(" ")}`)).toEqual([]);
  });
  it("every holding with its stop resting: then, and only then, the page says each has one", () => {
    const f = stopFacts(RESTING, { swing_stop: "broker_stop" }, ["swing_stop"]);
    expect([f.resting.length, f.byDesign.length, anyStop(f)]).toEqual([6, 0, true]);
    expect(holdingsLine(f)).toBe("Each of the 6 stocks it holds has a stop order at the broker.");
    expect(holdingsLine(f, "kaibo")).toBe("Each of the 6 stocks kaibo holds has a stop order at the broker.");
    expect(salesLine(f)).toBe("Sales go on as usual, and the stop orders at the broker stay in place.");
    expect(keepsStops(f)).toBe(" and keeps the stop orders that are at the broker");
    expect(stopSection(f).h).toBe("6. Every stock it holds has a stop order at the broker");
  });
  it("a mixed book says which stocks have what (the test kit's book: two resting, one by its list, one being placed again)", () => {
    const f = stopFacts(parseBook(RAW_BOOK, 1));
    expect(f).toMatchObject({ n: 4, resting: ["AAPL", "MSFT"], byDesign: ["ZZZQ"], rearming: ["COST"], missing: [] });
    expect(holdingsLine(f)).toBe("Of the 4 stocks it holds, 2 have a stop order at the broker (AAPL, MSFT); 1 has none because its rule sells by its list (ZZZQ); 1 has one being placed again (COST).");
    expect(stopSection(f).h).toBe("6. Some of the stocks it holds have a stop order at the broker");
  });
  it("a stop that should be there and is not is said as missing, never as in place", () => {
    const f = stopFacts(parseBook(rawBook((p) => ({ rule: "swing_stop", stop: p.symbol === "PFE" ? null : { price: 1, state: "resting" }, stop_state: p.symbol === "PFE" ? "missing" : "resting" })), 1));
    expect(f.missing).toEqual(["PFE"]);
    expect(holdingsLine(f)).toBe("Of the 6 stocks it holds, 5 have a stop order at the broker (ABBV, APA, BBY, BIIB, TMO); 1 should have one and has none (PFE).");
  });
  it("nothing held: what the running rule does, from the heartbeat's exit kind", () => {
    const empty: Book = { ...BY_DESIGN, positions: [] };
    expect(holdingsLine(stopFacts(empty, KINDS, ["trend_momentum"], 27))).toBe("It held no stocks at the last close.");
    expect(holdingsLine(stopFacts(empty), "kaibo")).toBe("kaibo held no stocks at the last close.");
    expect(stopSection(stopFacts(empty, KINDS, ["trend_momentum"], 27))).toEqual({ h: "6. A stop order at the broker depends on the rule", p: [
      "kaibo held no stocks at the last close. The rule running now keeps no stop order at the broker: it sells a stock by its list, at its weekly decision.",
      "The book as a whole has an end rule instead: if it falls 27% from its peak, kaibo sells all of it and buys no more in this run."] });
    expect(stopSection(stopFacts(empty, { swing_stop: "broker_stop" }, ["swing_stop"])).p[0])
      .toBe("kaibo held no stocks at the last close. The rule running now keeps a stop order at the broker for each stock it buys.");
    expect(stopSection(stopFacts(empty)).p).toEqual(["kaibo held no stocks at the last close. Positions shows it for each stock."]);
  });
  it("no book read: the page says it does not know, and nothing about stop orders anywhere else", () => {
    for (const f of [UNKNOWN_STOPS, stopFacts(undefined), stopFacts(null, KINDS, ["trend_momentum"], 27)]) {
      expect(f.known).toBe(false);
      expect(holdingsLine(f)).toBe("");
      expect(salesLine(f)).toBe("Sales go on as usual.");
      expect(keepsStops(f)).toBe("");
      expect(stopSection(f).p).toEqual(["This page could not read the holdings just now, so it does not say whether stop orders are at the broker. Positions shows it for each stock."]);
    }
  });
  it("the rhythm is said only when every list rule has the same one", () => {
    const two = parseBook(rawBook((p) => ({ rule: p.symbol < "C" ? "trend_momentum" : "mom_12_1_band", stop: null, stop_state: "none_by_design" })), 1);
    expect(stopFacts(two).cadence).toBeNull();
    expect(stopFacts(parseBook(rawBook(() => ({ rule: "mom_12_1_band~a", stop: null, stop_state: "none_by_design" })), 1)).cadence).toBe("monthly");
  });
});

// ---------------------------------------------------------------- 2. every page, every sheet

/** Everything a person can read on the mounted page: its text, then each sheet a control opens, one at a time (each is
 *  closed with its own Close button before the next opens). Elements are read apart, as a person reads them. */
async function readAll(): Promise<string> {
  const read = (el: Element = document.body) => text(el.innerHTML);
  const OPENERS = 'button[aria-haspopup="dialog"], button.row, button.halt-chip';
  const close = async () => {
    for (let i = 0; i < 4 && q('[role="dialog"]'); i++) {
      await doing(() => { q<HTMLButtonElement>('[role="dialog"] button.sheet-x')?.click(); });
      await settle(10);
    }
    if (q('[role="dialog"]')) throw new Error("a sheet stayed open");
  };
  const out = [read()];
  for (const d of all<HTMLElement>("details:not([open])")) d.setAttribute("open", "");
  out.push(read());
  // Safety's passed checks: turned over, each offers its sheet
  for (const b of all<HTMLButtonElement>('.ck-flip[aria-expanded="false"]')) await doing(() => { b.click(); });
  out.push(read());
  const n = all<HTMLElement>(OPENERS).length;
  for (let i = 0; i < n; i++) {
    const b = all<HTMLElement>(OPENERS)[i];
    if (!b || b.hasAttribute("disabled") || b.tabIndex < 0) continue;
    await activate(b);
    const sheet = q('[role="dialog"]');
    if (!sheet) continue;
    out.push(read(sheet));
    await close();
  }
  return out.join(" \n ");
}

const book = (b: Book): Seed => ({ key: ["book", 1], data: b });
const seedsFor = (seeds: Seed[], b: Book) => [...seeds.filter((s) => JSON.stringify(s.key) !== '["book",1]'), book(b)];
const overviewOf = (hb: Heartbeat, over: Partial<Overview> = {}): Overview => ({ ...emptyOverview(run), heartbeat: [hb], ...over });

describe("every page, with every position `none_by_design`: no page claims a stop order", () => {
  for (const p of PAGES) it(p.name, async () => {
    const ctx = ctxFor(run, { overview: overviewOf(beat(), { halts_today: [{ kind: "losses", reason: "3 in a row", ts: new Date().toISOString() }] }),
      risk: { severity: "breach", items: ["3 losses in a row: 60-minute pause"], red: [] }, stops: STOPS });
    await mount(p.el, { path: p.path, route: p.route, children: p.children, seeds: seedsFor(p.loaded, BY_DESIGN), ctx });
    expect(claims(await readAll())).toEqual([]);
  });

  it("and the check sees the sheets: the same sweep finds the claim once the holdings do have stop orders", async () => {
    const stops = stopFacts(RESTING, { swing_stop: "broker_stop" }, ["swing_stop"]);
    const home = PAGES.find((p) => p.name === "Home")!;
    await mount(home.el, { seeds: seedsFor(home.loaded, RESTING), ctx: ctxFor(run, { overview: overviewOf(beat()),
      risk: { severity: "breach", items: ["3 losses in a row: 60-minute pause"], red: [] }, stops }) });
    expect(claims(await readAll())).toContain("Each of the 6 stocks it holds has a stop order at the broker.");
  });
});

// ---------------------------------------------------------------- 3. the states with a sentence of their own

describe("each text the audit named, with the book as it is", () => {
  it("How kaibo decides: step 6 says there is no stop order, and why; steps 1 and 7 claim none", async () => {
    await mount(<HowItDecides />, { path: "/how", route: "/how", ctx: ctxFor(run, { overview: overviewOf(beat()), stops: STOPS }) });
    let t = text(document.body.innerHTML);
    for (const b of document.querySelectorAll<HTMLButtonElement>(".how-path button")) { await activate(b); t += ` ${text(q('[role="dialog"]')!.innerHTML)}`; } // the full text of each step
    expect(t).toContain("6. This rule keeps no stop order at the broker");
    expect(t).toContain("kaibo keeps no stop order at the broker for the 6 stocks it holds now. That is how the rule is written: it sells a stock by its list, at its weekly decision, and not at a price.");
    expect(t).toContain("The book as a whole has an end rule instead: if it falls 27% from its peak, kaibo sells all of it and buys no more in this run.");
    expect(t).toContain("Until they are in, it makes no new decision. Sales go on as usual.");
    expect(t).toContain("kaibo stops new buys. It keeps selling by its rule. A halt shows as a red line on every page.");
    expect(t).toContain(`${FAILSAFE_TEXT} ${FAILSAFE_NONE}`);
    expect(claims(t)).toEqual([]);
    expect(t).not.toMatch(/Every holding has|safety stop/);
    // the page is built from the facts, not from a list of fixed sentences
    expect(steps(STOPS).map((s) => s.h)[5]).toBe("6. This rule keeps no stop order at the broker");
    expect(steps(stopFacts(RESTING, { swing_stop: "broker_stop" }, ["swing_stop"]))[5].h).toBe("6. Every stock it holds has a stop order at the broker");
  });

  it("Home: a halt's sheet, the engine off in market hours, a skipped decision, a corporate action, late prices", async () => {
    vi.useFakeTimers({ now: new Date("2026-11-30T17:40:00Z"), toFake: ["Date"] }); // Mon 30 Nov 2026, 12:40 in New York
    const now = Date.now();
    const md = { ...MD, corporate_actions: ["TMO: stock split on 2026-12-09"], data_late: [{ session: "2026-11-27", deadline: "2026-11-28T03:30:00-05:00", rules: ["trend_momentum"] }],
      rules: { trend_momentum: { ...MD.rules.trend_momentum, note: "no decision today: none was taken after the last close" } } };
    const o = overviewOf(beat({ multi_day: md }, 600, now));
    await mount(<HomeStatus run={run} overview={o} risk={{ severity: "breach", items: ["3 losses in a row: 60-minute pause"], red: [] }}
      engineLive={false} engine={engineChip(o, run)} book={BY_DESIGN} />);
    const t = await readAll();
    expect(t).toContain(`kaibo applies its limits by itself. ${NO_STOP}`);        // the halt sheet (was: "Open trades keep their stop at the broker")
    expect(t).toContain(`Stocks already held stay held. ${NO_STOP_NAMED}`);       // the engine off (was: "Stops already at the broker stay there")
    expect(t).toContain(`so it bought and sold nothing new. ${NO_STOP}`);         // a skipped decision (was: "its stocks keep their safety stops")
    expect(t).toContain("so the multi-day rule makes no new decision until they arrive. Sales go on as usual."); // late prices
    expect(claims(t)).toEqual([]);
    expect(t).not.toMatch(/safety stops/);
  });

  it("the phone halt bar's sheet, and the database strip, in the shell", async () => {
    const o = { ...overviewOf(beat()), daily: [], segments: [], halts_today: [{ kind: "drift", reason: "x", ts: new Date().toISOString(), run_id: 1 }] };
    await mount(<Shell />, { seeds: [{ key: ["runs"], data: [run] }, { key: ["overview", 1], data: o }, book(BY_DESIGN),
      { key: ["trades-all", 1], data: { total: 0, rows: [] } }], children: <Route index element={<Live />} /> });
    await activate(q<HTMLButtonElement>("button.haltbar")!);
    const sheet = text(q('[role="dialog"]')!.innerHTML);
    expect(sheet).toContain(`kaibo applies its limits by itself. ${NO_STOP}`);
    expect(claims(sheet)).toEqual([]);
  });

  it("the sheet bodies on their own: a halt, the damaged journal", () => {
    const halt = { kind: "drift", reason: "positions differ", ts: "2026-11-27T15:00:00Z" };
    const ctx = ctxFor(run, { stops: STOPS });
    expect(text(render(<HaltSheetBody h={halt} />, { ctx }))).toContain(`kaibo applies its limits by itself. ${NO_STOP}`);
    expect(text(renderToStaticMarkup(<JournalSteps stops={STOPS} />))).toContain(NO_STOP_NAMED);
    // with no book read, neither says a word about stop orders
    for (const html of [render(<HaltSheetBody h={halt} />), renderToStaticMarkup(<JournalSteps />)]) {
      expect(claims(text(html))).toEqual([]);
      expect(text(html)).not.toMatch(/stop order|safety stop|at the broker/);
    }
  });

  it("the Engine page: the halt row, the watchdog and the safety net say what they do for multi-day stocks", async () => {
    const hb = beat();
    const health: HealthResp = { now: new Date().toISOString(), heartbeat: [hb, { process: "watchdog", ts: new Date().toISOString(), detail: { state: "watching" } }],
      halts: [{ kind: "drift", reason: "x", ts: new Date().toISOString(), run_id: 1 }], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } };
    await mount(<Health />, { ctx: ctxFor(run, { overview: overviewOf(hb), risk: { severity: "breach", items: ["Positions differ from the broker: entries halted"], red: [] }, stops: STOPS }),
      seeds: [{ key: ["health"], data: health }, { key: ["llm_budget"], data: { day: "2026-11-27", day_usd: 0, month_usd: 0, state: "ok", alert: false,
        caps: { daily_soft: 1, monthly_alert: 15, monthly_hard: 20 }, calls_today: 0, open_reserved_usd: 0, by_purpose: {} } }, { key: ["summary_spend"], data: null }] });
    const t = await readAll();
    expect(t).toContain(`kaibo applies its limits by itself. ${NO_STOP}`);
    expect(t).toContain(WATCHDOG_TEXT);
    expect(t).toContain(SAFETY_NET_TEXT);
    expect(WATCHDOG_TEXT).toBe("A separate process on the same Mac. If kaibo goes quiet while the market is open, it cancels buys that have not filled "
      + "and puts an emergency stop order, 10% below the last price, only under stocks whose rule was tested with stop orders (the rules here were not: they sell by their list). 5 minutes before the close it sells day-trade shares only. It does not sell the multi-day stocks.");
    expect(SAFETY_NET_TEXT).toBe("If kaibo has not checked in for more than 3 minutes while the market is open, the database does the backup guard's job by itself, even if your Mac is off: "
      + "it cancels buys that have not filled and puts an emergency stop order only under stocks whose rule was tested with stop orders. 4 minutes before the close it sells day-trade shares only. It does not sell the multi-day stocks.");
    expect(claims(t)).toEqual([]);
  });

  it("Positions keeps its one true line: 'Safety stop at the broker: none by design'", async () => {
    await mount(<Positions />, { ctx: ctxFor(run, { overview: overviewOf(beat()), stops: STOPS }),
      seeds: [book(BY_DESIGN), { key: ["md-plan", 1], data: null }, { key: ["trades", 1, 0], data: { total: 0, rows: [] } }, { key: ["md-sold", 1, 50], data: [] }] });
    const t = await readAll();
    expect(t).toContain("Safety stop at the broker none by design: the rule sells by its list at a close");
    // the audit's acceptance test: "stop at the broker" appears nowhere else
    expect(t.replace(/Safety stop at the broker none by design/g, "").match(/stop at the broker/gi)).toBeNull();
    expect(claims(t)).toEqual([]);
  });

  it("the database out of reach, and a paused run's 'Next' line, claim nothing", () => {
    const db = text(renderToStaticMarkup(<ErrorState what="The run overview" error={new TypeError("Failed to fetch")} />));
    expect(db).toContain("This is the database, not the engine. The engine runs on its own.");
    const next = nextAction({ run: { kind: "paper", status: "paused" }, detail: beat().detail, engine: { live: true, asleep: false }, held: 6 })!;
    expect(next).toBe("Next: no new buys while the run is paused; sales still go out");
    expect(claims(`${db} ${next}`)).toEqual([]);
    expect(`${db} ${next}`).not.toMatch(/stops? /i);
  });
});

// ---------------------------------------------------------------- 4. the source

describe("no screen writes a stop order as a fixed fact", () => {
  const files = import.meta.glob<string>(["./**/*.ts", "./**/*.tsx", "!./**/*.test.ts", "!./**/*.test.tsx"], { query: "?raw", import: "default", eager: true });
  /** Code and comments left out as far as a line-based reading can: what is left is what a screen can show. */
  const shown = (src: string) => src.replace(/\/\*[\s\S]*?\*\//g, " ").split("\n").filter((l) => !/^\s*(\/\/|\*|import |export \{)/.test(l)).map((l) => l.replace(/\s\/\/ .*$/, "")).join("\n");
  // Files that may hold such words, each with the reason. Everything else must be clean.
  const ALLOWED: Record<string, RegExp[]> = {
    // the one place the conditional sentences are written, each behind the stop state that makes it true
    "./lib/stopfacts.ts": CLAIMS,
    "./lib/stopwords.ts": CLAIMS, // its second half, apart from the first load
    // a DAY position's own sheet (its stop and target are bracket orders at the broker, shown with their prices), and
    // the holding sheet's row label, whose value is the stop's state ("none by design" for a list rule)
    "./pages/Positions.tsx": [/\bstops? at the broker\b/i, /\bstop and target rest\b/i],
    // generated from the engine's registry (src/kaibot/engine/event_names.py, tests/test_event_names.py holds the two
    // equal): `data_entry_block` reads "(sales and stops go on)", meaning that neither is blocked. Backend-quant's file.
    "./lib/eventNames.ts": [/\bsales,? (and )?(safety )?stops\b/i],
    // this folder's fixtures and test kits are not screens
  };
  const skip = (path: string) => /\/(a11y|data)\/|testkit/.test(path);

  it("reads the app's own files", () => {
    expect(Object.keys(files).length).toBeGreaterThan(100);
    for (const f of ["./pages/HowItDecides.tsx", "./lib/helpwords.ts", "./components/StatusRows.tsx", "./components/Shell.tsx", "./pages/Safety.tsx", "./lib/stopfacts.ts", "./lib/stopwords.ts"]) expect(files[f], f).toBeTypeOf("string");
  });
  it("only lib/stopfacts.ts (and the listed, true exceptions) holds a sentence about a holding's stop order", () => {
    const found: string[] = [];
    for (const [path, src] of Object.entries(files)) {
      if (skip(path)) continue;
      const allowed = ALLOWED[path] ?? [];
      for (const line of shown(src).split("\n")) {
        for (const re of CLAIMS) {
          if (re.test(line) && !allowed.some((a) => a.test(line))) found.push(`${path}: ${line.trim().slice(0, 140)}`);
        }
      }
    }
    expect(found).toEqual([]);
  });
});
