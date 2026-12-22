// @vitest-environment jsdom
// Live marks, the polling itself (stakeholder, 19 Nov 2026). Home is mounted in jsdom with the clock in the test's
// hands and /api/marks replaced by a counter, so each rule can be seen happening:
// - the market is open and the tab is visible: one request at once, then one every 10 seconds, and the figures follow;
// - the tab is hidden: no request; the prices on screen go stale after 30 s and the page falls back by itself;
// - the market is closed: no request at all, however long the page stays up; the open arrives: the first request;
// - a request that fails is not tried again before the next poll, and the last answer is dropped at 30 s;
// - no line says how old the prices are while they are live (stakeholder, 23 Nov 2026); the shared freshness cue
//   (#604, lib/freshness.ts) says "A few minutes old" while the market is open and a held stock has had no price for
//   more than a minute, and goes when prices come back. A dropped stream alone is not late: the 10 s poll goes on.
// And axe on Home and Positions in the live state and in the fallback (the other states are in a11y/pages.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { audit, lines } from "./a11y/axe";
import { mount, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { parseBook, parseSeries } from "./lib/book";
import type { Marks } from "./lib/marks";
import { Live, loadLow } from "./pages/Home";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun, render } from "./pages/testkit";
await loadLow(); // Home's second file, as on a page that has settled

const asked = vi.hoisted(() => ({ marks: vi.fn<() => Promise<unknown>>(), prices: vi.fn<(on: (s: unknown) => void, onDown?: (down: boolean) => void) => () => void>() }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "marks" ? asked.marks : k === "prices" ? asked.prices : never) }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const SESSION = "2026-11-18";
const pos = (symbol: string, qty: number, avg: number, mark: number) =>
  ({ rule: "trend_momentum", symbol, qty, avg_cost: avg, mark, last: mark, opened_session: SESSION, dividends: 0, stop: null, stop_state: "none_by_design", exit: "target_list" });
const BOOK = parseBook({ run_id: 7, session: SESSION,
  mtm: { ts: "2026-11-18T21:05:00Z", at_close: true, cash: 91784.86, invested: 3212.4, equity: 94997.26, equity_reported: 94997.26,
    start_equity: 95000, prev_close_equity: 95000, open_equity: null, dividends_to_date: 0 },
  positions: [pos("XOM", 20, 160.59, 160.62)], exposure: { gross: 0.03, overnight: 0.03, cap: null, by_rule: [], market_filter: [] },
  reconciled: { ok: true, ts: "2026-11-18T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const SERIES = parseSeries([{ session: "2026-11-17", close_equity: 95000, marked: true }, { session: SESSION, close_equity: 94997.26, marked: true }]);
const run = paperRun({ id: 7, amount_usd: 95000 });
const overview = (o: Partial<Overview> = {}): Overview => ({ ...emptyOverview(run),
  daily: [{ session: "2026-11-17", pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: -0.012294, trades: 0 },
    { session: SESSION, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: -0.009749, trades: 0 }],
  heartbeat: [{ process: "engine", ts: "2026-11-19T17:39:55Z", detail: { state: "trading", next_open: "2026-11-20T09:30:00-05:00" } }],
  ledger: { ts: "2026-11-19T17:39:21Z", cash: 94960, positions: {}, equity_venue: 94960, equity_shadow: 94960 }, today: { trades: 0, pnl: 0 }, ...o });
const seeds = [{ key: ["trades-all", 7], data: { total: 0, rows: [] } }, { key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: SERIES }];

/** What /api/marks answers: XOM at `price`, read `age` milliseconds ago. */
const xom = (price: number, age = 2_000) => async (): Promise<Marks> => ({ at: Date.now() - age, by: { XOM: { qty: 20, price, prevClose: 160.58 } } });
const OPEN = "2026-11-19T17:40:00Z"; // Thursday 12:40 in New York
const start = async (now: string, o = overview(), with_ = seeds) => {
  vi.useFakeTimers({ now: new Date(now), toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  await mount(<Live />, { ctx: ctxFor(run, { overview: o }), seeds: with_ });
  await pass(50);
};
/** Let `ms` of the page's time pass: timers, polls and their answers. */
const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
/** Any line about the figures' age, as the page had before 23 Nov 2026. */
const AGE = /s ago|ago by the engine|Live ·|At [A-Za-z']+ close|Updated/;
/** The freshness cue, or null when every figure is live. */
const paused = () => document.querySelector(".fresh")?.textContent ?? null;
const LATE = /^(Pot|Holdings): A few minutes old$/;
const tab = async (state: "hidden" | "visible") => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  await act(async () => { window.dispatchEvent(new Event("visibilitychange")); });
};

beforeEach(() => { asked.marks.mockReset(); asked.prices.mockReset(); asked.prices.mockImplementation(() => () => {}); });
afterEach(async () => { await unmount(); await tab("visible"); vi.useRealTimers(); });

describe("the market is open and the tab is visible", () => {
  it("asks at once, then every 10 seconds; the pot, today and the holding follow, and nothing counts the seconds", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN);
    expect(asked.marks).toHaveBeenCalledTimes(1);
    expect(page()).toContain("Paper pot$94,958.46");           // 94,997.26 + 20 x (158.68 - 160.62)
    expect(page()).toContain("−$38.80 today");
    expect(page()).toContain("$3,173.60−$38.20−1.21% today");
    expect(page()).not.toMatch(AGE);
    await pass(3_000);
    expect(page()).not.toMatch(AGE);
    expect(paused()).toBeNull();
    expect(asked.marks).toHaveBeenCalledTimes(1);
    asked.marks.mockImplementation(xom(159.68, 1_000));
    await pass(7_000);
    expect(asked.marks).toHaveBeenCalledTimes(2);
    expect(page()).toContain("Paper pot$94,978.46");
    expect(page()).toContain("−$18.80 today");
    expect(page()).toContain("$3,193.60−$18.20−0.59% today");
    await pass(60_000);
    expect(asked.marks).toHaveBeenCalledTimes(8);              // one a poll: 6 a minute, never more
  });

  it("a number that moved is tinted for a moment by Tick, and nothing on the page loops", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN);
    // the engine's figure was on screen first (94,960.00): replacing it with the live one is not a move, so no tint
    expect(document.querySelectorAll(".tint-up, .tint-down")).toHaveLength(0);
    asked.marks.mockImplementation(xom(159.68, 1_000));
    await pass(10_000);
    expect(document.querySelector(".hero .tint-up")?.textContent).toBe("$94,978.46");
    await pass(700);
    expect(document.querySelectorAll(".tint-up, .tint-down")).toHaveLength(0);
    // the chart's point follows the live pot without its pop: a pop every 10 seconds would be a loop
    expect(document.querySelectorAll(".point-pop, .point-pulse")).toHaveLength(0);
  });

  it("the function cannot answer here (a preview without keys): the engine's figures, and no line about them", async () => {
    asked.marks.mockResolvedValue(null);
    await start(OPEN);
    expect(asked.marks).toHaveBeenCalledTimes(1);
    expect(page()).toContain("Paper pot$94,960.00");
    expect(page()).toContain("$3,212.40+$0.60");
    expect(page()).not.toMatch(/% today/);
    expect(page()).not.toMatch(AGE);
    await pass(60_000);
    expect(paused()).toBeNull();                               // no prices here at all, and the minute row is live
    await pass(60_000);
    // the pot is the engine's minute row, written 2.6 min ago by now (this page's overview is not polled here)
    expect(paused()).toBe("Pot: A few minutes old");
    expect(document.querySelector(".hold-end .day")).toBeNull(); // the kept place is given back
  });

  it("a request that fails is not tried again; the last prices are dropped at 30 s, and paused after a minute", async () => {
    asked.marks.mockImplementationOnce(xom(158.68)).mockRejectedValue(new TypeError("Failed to fetch"));
    await start(OPEN);
    await pass(10_000);
    expect(asked.marks).toHaveBeenCalledTimes(2);              // the poll, once: no retry
    expect(page()).toContain("Paper pot$94,958.46");           // one missed poll does not flip the page
    await pass(17_000);
    expect(page()).toContain("Paper pot$94,958.46");
    await pass(1_500);
    expect(page()).toContain("Paper pot$94,960.00");
    expect(page()).toContain("$3,212.40+$0.60");
    expect(page()).not.toMatch(/% today/);
    expect(page()).not.toMatch(AGE);
    expect(paused()).toBeNull();                               // 30 s: the figures fall back, but no pause yet
    expect(document.querySelectorAll(".tint-up, .tint-down")).toHaveLength(0); // a change of source is not a move: no tint
    expect(document.querySelector(".hold-end .day")).toBeNull(); // nothing is coming: no place is kept
    expect(asked.marks).toHaveBeenCalledTimes(3);              // 0, 10 and 20 s
    asked.marks.mockImplementation(xom(158.68, 500));
    await pass(2_000);
    expect(asked.marks).toHaveBeenCalledTimes(4);
    expect(page()).toContain("Paper pot$94,958.46");           // and back, when the function answers again
    expect(paused()).toBeNull();
  });
});

describe("the S&P 500 side moves with SPY now (stakeholder, 24 Nov 2026)", () => {
  // the line's last close: SPY from the same start over the two booked sessions (daily spy_ret)
  const SPY_CLOSE = 95000 * (1 - 0.012294) * (1 - 0.009749);
  const withSpy = (price: number, age = 2_000, prevSession = SESSION) => async (): Promise<Marks> => ({ ...(await xom(158.68)()),
    spy: { price, at: Date.now() - age, prevClose: 659.3, prevSession } });
  const legend = () => [...document.querySelectorAll(".chart-legend > span")].map((e) => (e.textContent ?? "").replace(/\s+/g, " ").trim());
  const usd = (v: number) => `$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const whole = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;

  it("the hero, 'Ahead of / Behind the S&P 500' and the legend read the same live point", async () => {
    asked.marks.mockImplementation(withSpy(662.1));
    await start(OPEN);
    const pot = 94958.46, spy = SPY_CLOSE * (662.1 / 659.3), vs = (pot - 95000) - (spy - 95000);
    expect(page()).toContain(`Paper pot${usd(pot)}`);
    const [k, sp] = legend();
    expect(k).toContain(whole(pot));
    expect(sp).toMatch(new RegExp(`^SPY, same start \\${whole(spy)} `));
    expect(page()).toContain(`${vs >= 0 ? "Ahead of" : "Behind"} the S&P 500 by ${usd(vs)}`);
    expect(page()).not.toContain("last close");
    // SPY moves, our stocks do not: the gap and the legend follow at the next poll
    asked.marks.mockImplementation(withSpy(665));
    await pass(10_000);
    const spy2 = SPY_CLOSE * (665 / 659.3), vs2 = (pot - 95000) - (spy2 - 95000);
    expect(legend()[1]).toContain(whole(spy2));
    expect(page()).toContain(`${vs2 >= 0 ? "Ahead of" : "Behind"} the S&P 500 by ${usd(vs2)}`);
    expect(legend()[0]).toContain(whole(pot));
  });

  it("no fresh SPY price: the last close, and both the gap and the legend say so", async () => {
    for (const make of [xom(158.68), withSpy(662.1, 45_000), withSpy(662.1, 2_000, "2026-11-17")]) {
      asked.marks.mockImplementation(make);
      await start(OPEN);
      const pot = 94958.46, vs = (pot - 95000) - (SPY_CLOSE - 95000);
      expect(page()).toContain(`Paper pot${usd(pot)}`);
      expect(legend()[0]).toContain(whole(pot));
      expect(legend()[1]).toMatch(new RegExp(`^SPY, same start \\(last close\\) \\${whole(SPY_CLOSE)} `));
      expect(page()).toContain(`${vs >= 0 ? "Ahead of" : "Behind"} the S&P 500 at last close by ${usd(vs)}`);
      await unmount();
    }
  });
});

describe("#719: the same amount in SPY beside the fully invested S&P 500", () => {
  // the series as kb_equity_series sends it, with the ledger's gross (invested / the venue's equity) at each close:
  // 2% invested at Tuesday's close, 3.4% at Wednesday's (the book's 3,212.40 of 94,997.26)
  const GROSS = [0.02, 3212.4 / 94997.26];
  const matchedSeries = parseSeries([{ session: "2026-11-17", close_equity: 95000, marked: true, gross: GROSS[0] },
    { session: SESSION, close_equity: 94997.26, marked: true, gross: GROSS[1] }]);
  const withSeries = seeds.map((x) => (x.key[0] === "equity_series" ? { ...x, data: matchedSeries } : x));
  const withSpy = (price: number, age = 2_000) => async (): Promise<Marks> => ({ ...(await xom(158.68)()),
    spy: { price, at: Date.now() - age, prevClose: 659.3, prevSession: SESSION } });
  /** The hero's two lines, as the page shows them side by side. */
  const both = () => [...document.querySelectorAll(".home-change > span.muted")].map((e) => e.textContent);
  /** The Details rows from "S&P 500 (SPY)" on, label and figure. */
  const details = () => [...document.querySelectorAll(".home-details-body > .kv")][0].textContent!.replace(/\s+/g, " ").trim();
  // SPY over the two sessions: fully invested, and at the invested share of the close before (Tuesday: 0, the start)
  const SAME_CLOSE = 95000 * (1 + GROSS[0] * -0.009749);

  // #1332 c: with the invested share known, the hero keeps only the same amount in SPY; the S&P 500 lead is in Details
  it("live (SPY now): both lines move with SPY, the matched one by the last close's invested share", async () => {
    asked.marks.mockImplementation(withSpy(662.1));
    await start(OPEN, overview(), withSeries);
    const k = 662.1 / 659.3, pot = 94958.46, same = SAME_CLOSE * (1 + GROSS[1] * (k - 1));
    expect(both()).toMatchInlineSnapshot(`
      [
        "Behind the same amount in SPY by $36.66",
      ]
    `);
    expect(both()[0]).toBe(`Behind the same amount in SPY by $${Math.abs(pot - same).toFixed(2)}`);
    expect(details()).toMatchInlineSnapshot(`"S&P 500 (SPY) price, same start−1.78%Ahead of the S&P 500$1,646.55The same amount in SPY (at the pot's invested share)−0.01%Behind the same amount in SPY$36.66"`);
    expect(document.querySelector(".home-details-body")!.textContent).toContain("The same amount in SPY: SPY held at the pot's own invested share each day, the rest in cash.");
  });

  it("no fresh SPY price: both lines hold the last close and both say so", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN, overview(), withSeries);
    expect(both()).toMatchInlineSnapshot(`
      [
        "Behind the same amount in SPY at last close by $23.02",
      ]
    `);
    expect(both()[0]).toBe(`Behind the same amount in SPY at last close by $${Math.abs(94958.46 - SAME_CLOSE).toFixed(2)}`);
  });

  it("the market closed: closes on both sides, no note", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start("2026-11-19T12:00:00Z", overview({ ledger: null, heartbeat: [] }), withSeries);
    expect(both()).toMatchInlineSnapshot(`
      [
        "Ahead of the same amount in SPY by $15.78",
      ]
    `);
    expect(both()[0]).toBe(`Ahead of the same amount in SPY by $${(94997.26 - SAME_CLOSE).toFixed(2)}`);
  });

  it("a series without exposure (before the ledger sent it): only the fully invested line, as before", async () => {
    asked.marks.mockImplementation(withSpy(662.1));
    await start(OPEN);
    expect(both()).toHaveLength(1);
    expect(both()[0]).toMatch(/^Ahead of the S&P 500 by \$/);
    expect(page()).not.toContain("same amount");
  });
});

describe("the tab is hidden", () => {
  it("makes no request; what is on screen stops being called live after 30 s; coming back asks at once", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN);
    await tab("hidden");
    await pass(45_000);
    expect(asked.marks).toHaveBeenCalledTimes(1);
    expect(page()).toContain("Paper pot$94,960.00");
    expect(page()).not.toMatch(AGE);
    expect(document.querySelector(".hold-end .day")).toBeNull();
    let answer: (m: Marks) => void = () => {};
    asked.marks.mockImplementation(() => new Promise<Marks>((done) => { answer = done; }));
    await tab("visible");
    await pass(50);
    expect(asked.marks).toHaveBeenCalledTimes(2);
    expect(document.querySelector(".hold-end .day")?.textContent).toBe("\u00a0"); // the row keeps the line's place while it asks
    answer(await xom(158.68)());
    await pass(50);
    expect(page()).toContain("Paper pot$94,958.46");
    expect(paused()).toBeNull();
    expect(document.querySelector(".hold-end .day")?.textContent).toBe("−1.21% today");
  });
});

describe("a hidden tab is not paused prices", () => {
  it("hidden 90 s, then back: no 'Prices paused' while hidden, while the first answer is on its way, or after it", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN);
    await tab("hidden");
    await pass(90_000);                                        // the last prices are 92 s old, the minute's timer has fired
    expect(asked.marks).toHaveBeenCalledTimes(1);
    expect(paused()).toBeNull();
    let answer: (m: Marks) => void = () => {};
    asked.marks.mockImplementation(() => new Promise<Marks>((done) => { answer = done; }));
    await tab("visible");
    await pass(50);
    expect(asked.marks).toHaveBeenCalledTimes(2);
    expect(paused()).toBeNull();                               // asking again: the old prices are not a pause
    await pass(3_000);
    expect(paused()).toBeNull();
    asked.marks.mockImplementation(xom(158.68));
    answer(await xom(158.68)());
    await pass(50);
    expect(paused()).toBeNull();
    expect(page()).toContain("Paper pot$94,958.46");
    await pass(61_000);                                        // the polls go on: still fresh, still no cue
    expect(asked.marks.mock.calls.length).toBeGreaterThanOrEqual(7);
    expect(paused()).toBeNull();
  });
  it("back, and the answer fails: the old prices are 'a few minutes old' then", async () => {
    asked.marks.mockImplementationOnce(xom(158.68)).mockRejectedValue(new TypeError("Failed to fetch"));
    await start(OPEN);
    await tab("hidden");
    await pass(90_000);
    await tab("visible");
    await pass(50);
    expect(paused()).toMatch(LATE);
  });
});

describe("the market is closed", () => {
  it("no request at all, however long the page stays up; the booked close is shown, unnamed and never paused", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start("2026-11-19T12:00:00Z", overview({ ledger: null, heartbeat: [] })); // 07:00 in New York
    await pass(5 * 60_000);
    expect(asked.marks).not.toHaveBeenCalled();
    expect(page()).toContain("Paper pot$94,997.26");
    expect(page()).not.toMatch(AGE);
    expect(paused()).toBeNull();
    expect(page()).toContain("$3,212.40+$0.60");
  });

  it("evening, weekend and a holiday: no request", async () => {
    const thanksgiving = overview({ ledger: null, heartbeat: [{ process: "engine", ts: "2026-11-25T21:20:00Z", detail: { state: "market_closed", next_open: "2026-11-27T09:30:00-05:00" } }] });
    for (const [when, o] of [["2026-11-19T21:00:00Z", overview()], ["2026-11-21T17:40:00Z", overview({ ledger: null })], ["2026-11-26T17:40:00Z", thanksgiving]] as const) {
      asked.marks.mockImplementation(xom(158.68));
      await start(when, o);
      await pass(60_000);
      expect(asked.marks, when).not.toHaveBeenCalled();
      expect(page(), when).not.toMatch(AGE);
      // W6-4 (#1578): on a weekday evening the pot is still the engine's 12:39 ET row (the close was not booked in this
      // mock): it says its time. With no row from that day (the weekend, the holiday) nothing is said.
      expect(paused(), when).toBe(when === "2026-11-19T21:00:00Z" ? "Pot: As of 12:39 ET · today's close not booked yet" : null);
      await unmount();
    }
  });

  it("the open arrives while the page is up: the first request follows within half a minute", async () => {
    asked.marks.mockImplementation(xom(160.9));
    const before = overview({ ledger: null, heartbeat: [{ process: "engine", ts: "2026-11-19T14:29:30Z", detail: { state: "market_closed", next_open: "2026-11-19T09:30:00-05:00" } }] });
    await start("2026-11-19T14:29:45Z", before); // 09:29:45 in New York
    expect(asked.marks).not.toHaveBeenCalled();
    expect(page()).not.toMatch(AGE);
    await pass(30_100); // the page looks at the clock again: the market is open, so it asks
    await pass(100);    // and the answer is drawn
    expect(asked.marks).toHaveBeenCalledTimes(1);
    expect(page()).toContain("Paper pot$95,002.86");
  });

  it("the close arrives while the page is up: the requests stop", async () => {
    asked.marks.mockImplementation(xom(158.68));
    await start("2026-11-19T20:59:30Z"); // 15:59:30 in New York
    expect(asked.marks).toHaveBeenCalledTimes(1);
    await pass(45_000);
    const n = asked.marks.mock.calls.length;
    expect(n).toBeLessThanOrEqual(4);
    await pass(10 * 60_000);
    expect(asked.marks).toHaveBeenCalledTimes(n);
    expect(page()).not.toMatch(AGE);
    // closed: never "paused"; but the pot is still the engine's 12:39 ET row, and its close is not booked (W6-4, #1578)
    expect(paused()).toBe("Pot: As of 12:39 ET · today's close not booked yet");
  });
});

describe("streamed prices (scripts/price_stream.py over Supabase Realtime)", () => {
  /** The channel as api.prices hands it to the page: `send` plays one broadcast from the relay. */
  const channel = () => {
    const c: { on: ((s: unknown) => void) | null; down: ((d: boolean) => void) | null; left: number;
      send: (prices: Record<string, number>) => Promise<void>; drop: (d: boolean) => Promise<void> } = {
      on: null, down: null, left: 0,
      send: async (prices) => { await act(async () => { c.on?.({ at: Date.now(), asOf: new Date().toISOString(), prices }); }); },
      drop: async (d) => { await act(async () => { c.down?.(d); }); },
    };
    asked.prices.mockImplementation((on, down) => { c.on = on; c.down = down ?? null; return () => { c.left++; c.on = null; c.down = null; }; });
    return c;
  };

  it("a message replaces the polled price within the second; 5 s of silence: back on the 10 s poll, without a word", async () => {
    const c = channel();
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN);
    expect(asked.prices).toHaveBeenCalledTimes(1);
    expect(page()).toContain("Paper pot$94,958.46");
    await c.send({ XOM: 159.18 });
    expect(page()).toContain("Paper pot$94,968.46");           // 94,997.26 + 20 x (159.18 - 160.62)
    expect(page()).not.toMatch(AGE);
    await pass(1_000); await c.send({ XOM: 159.68 });
    expect(page()).toContain("Paper pot$94,978.46");
    expect(asked.marks).toHaveBeenCalledTimes(1);              // the poll keeps its own pace
    await pass(5_100);                                         // silent for more than 5 s
    expect(page()).toContain("Paper pot$94,958.46");           // the polled price again, without a word
    expect(page()).not.toMatch(/error|offline|lost/i);
    expect(paused()).toBeNull();
  });

  it("the stream drops while the poll goes on: nothing is said, the 10 s poll keeps the prices live", async () => {
    const c = channel();
    asked.marks.mockImplementation(xom(158.68));
    await start(OPEN);
    await c.send({ XOM: 159.18 });
    expect(paused()).toBeNull();
    await c.drop(true);
    await pass(90_000);
    expect(paused()).toBeNull();
    expect(page()).not.toMatch(AGE);
  });

  it("no price for a held stock for more than a minute (stream and poll both silent): 'a few minutes old'; a price ends it", async () => {
    const c = channel();
    asked.marks.mockImplementationOnce(xom(158.68, 0)).mockRejectedValue(new TypeError("Failed to fetch"));
    await start(OPEN);
    await c.send({ XOM: 159 });
    await pass(59_900);
    expect(paused()).toBeNull();                               // under a minute since the last streamed price
    await pass(200);
    expect(paused()).toMatch(LATE);                            // drawn by itself, at the minute, with no new render
    expect(document.querySelector(".fresh")?.getAttribute("role")).toBe("status");
    await c.send({ XOM: 159.1 });
    expect(paused()).toBeNull();
  });

  it("a stream never makes stale polled figures live, and the channel is left when the market closes", async () => {
    const c = channel();
    asked.marks.mockImplementationOnce(xom(158.68)).mockRejectedValue(new TypeError("Failed to fetch"));
    await start("2026-11-19T20:59:00Z", overview({ ledger: { ts: "2026-11-19T20:58:40Z", cash: 94960, positions: {}, equity_venue: 94960, equity_shadow: 94960 } }));  // 15:59 in New York
    for (let i = 0; i < 29; i++) { await c.send({ XOM: 159 }); await pass(1_000); }
    expect(page()).not.toMatch(AGE);                          // the poll is 30 s old: not live, stream or not
    expect(paused()).toBeNull();                               // the stream still prices XOM, the minute row is fresh
    expect(page()).toContain("Paper pot$94,960.00");           // the engine's figure, not the streamed price
    expect(c.left).toBe(0);
    await pass(60_000);                                        // 16:00 has passed
    expect(c.left).toBe(1);
  });
});

describe("axe: the live state and its fallback", () => {
  it("Home and Positions: no serious or critical finding, live, in the fallback and late; no line about the age while live", async () => {
    for (const [marks, old] of [[await xom(158.68)(), 2_000], [null, 0], [await xom(158.68)(), 61_000]] as const) {
      vi.useFakeTimers({ now: new Date(OPEN), toFake: ["Date"] });
      const m = marks && { ...marks, at: Date.now() - old };
      const all = [...seeds, { key: ["marks"], data: m }, { key: ["md-plan", 7], data: null }, { key: ["health"], data: null }];
      const home = render(<Live />, { ctx: ctxFor(run, { overview: overview() }), seeds: all });
      const pos = render(<Positions />, { ctx: ctxFor(run, { overview: overview() }), seeds: all, path: "/positions", route: "/positions" });
      vi.useRealTimers();
      for (const html of [home, pos]) {
        expect(/class="fresh recent"[^>]*>.*?A few minutes old<\/p>/.test(html)).toBe(old > 60_000);
      }
      expect(lines(await audit(home))).toEqual([]);
      expect(lines(await audit(pos))).toEqual([]);
    }
  });
});
