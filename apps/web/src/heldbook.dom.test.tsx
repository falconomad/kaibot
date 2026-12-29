// @vitest-environment jsdom
// R5-APP-1, second correction: between a trade and the booking of its close the pages have two sources, the last booked close
// (kb_book) and the engine's minute row (kb_overview `ledger`). Every state of the two, in one table: what was sold, bought and
// resized since the close, and a row that is fresh, of an earlier day, or missing. In each: the words, and invested + cash = the pot,
// with the same figures on Home, Portfolio, the header's facts and the questions.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { heldBook, parseBook, parseSeries } from "./lib/book";
import { flattenWords } from "./lib/controlwords";
import { extendedView } from "./lib/extended";
import { money } from "./lib/fmt";
import { investedShare, liveBook, potLive } from "./lib/marks";
import { runDay } from "./lib/runday";
import { shellFacts } from "./lib/shellstate";
import { holding, noHoldings, soldSince } from "./lib/startover";
import { askHeld } from "./lib/startrun";
import { holdingsLine } from "./lib/stopfacts";
import { Live, loadLow } from "./pages/Home";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });

type S = [symbol: string, qty: number, avg: number, mark: number];
const CLOSE: S[] = [["NVDA", 3, 148.74, 162.36], ["KO", 6, 71.46, 71.04], ["V", 1, 277.88, 279.08]];
const NOW_PX: Record<string, number> = { NVDA: 163, KO: 70.5, V: 281, LLY: 812, XOM: 115 };
const sum = (l: S[]) => l.reduce((a, [, q, , m]) => a + q * m, 0), cents = (v: number) => Math.round(v * 100);
const CASH = 9000, POT0 = CASH + sum(CLOSE); // 10,192.40
const book = (l: S[], session = "2026-12-15", cash = CASH) => parseBook({ run_id: 7, session, mtm: { ts: `${session}T21:05:00Z`, cash, invested: sum(l), equity: cash + sum(l), equity_reported: cash + sum(l), start_equity: 10_000, prev_close_equity: 10_100, dividends_to_date: 0 },
  positions: l.map(([symbol, qty, avg_cost, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost, mark, last: mark, opened_session: "2026-12-09", sector: "XLK", dividends: 0, stop: null, stop_state: "none_by_design", exit: "target_list" })),
  exposure: { gross: 0.1, by_rule: [] }, reconciled: { ok: true, ts: "x", positions: {}, cash_diff: 0 } }, 7);
const BOOK = book(CLOSE);
const SERIES = parseSeries([{ session: "2026-12-14", close_equity: 10_100, marked: true }, { session: "2026-12-15", close_equity: POT0, marked: true }]);
/** The row after trading from CLOSE to `held` at the prices of now: what is sold goes to the cash, what is bought comes out of it. */
const row = (held: S[], ts: string, settling: string[] = []) => {
  const qty = (l: S[], s: string) => l.find((x) => x[0] === s)?.[1] ?? 0;
  const cash = CASH - [...new Set([...CLOSE, ...held].map((x) => x[0]))].reduce((a, s) => a + (qty(held, s) - qty(CLOSE, s)) * NOW_PX[s], 0);
  const eq = Math.round((cash + held.reduce((a, [s, q]) => a + q * NOW_PX[s], 0)) * 100) / 100;
  return { ts, cash, positions: {}, equity_venue: eq, equity_shadow: eq, multi_day: { v: 1, cash_ledger: cash, settling, invested: held.reduce((a, [s, q]) => a + q * NOW_PX[s], 0),
    positions: held.map(([symbol, q, avg_cost]) => ({ rule: "trend_momentum", symbol, qty: q, avg_cost, mark: NOW_PX[symbol], value: q * NOW_PX[symbol] })) } };
};
const RUN = paperRun({ id: 7, amount_usd: 10_000, level: "balanced", started_on: "2026-11-16", status: "running" });
const over = (ledger: Overview["ledger"]): Overview => ({ ...emptyOverview(RUN), ledger });
const link = { offline: false, dbDown: false, since: null };
const draw = async (el: React.ReactElement, o: Overview, b = BOOK, path = "/") => {
  await loadLow();
  await mount(el, { ctx: ctxFor(o.run, { overview: o }), path, route: path.split("?")[0], seeds: [{ key: ["book", 7], data: b }, { key: ["equity_series", 7], data: SERIES }, { key: ["trades", 7, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", 7, 50], data: { rows: [] } }] });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
};

// [what happened, what the run holds now, what the page says of it on the day itself, and once that day is past]
const [N, K, V] = CLOSE, LLY: S = ["LLY", 1, 810, 812], XOM: S = ["XOM", 4, 114, 115], K2: S = ["KO", 4, 71.46, 71.04];
const D = "on Wed 16 Dec", B = "once that day's close is booked";
const STATES: [string, S[], string | null, string | null][] = [
  ["nothing", [N, K, V], null, null],
  ["a stock bought", [N, K, V, LLY], "LLY is new today; what is still held shows here after the close.", `LLY is new ${D}; what is still held shows here ${B}.`],
  ["part of one sold", [N, K2, V], "The number of shares of KO changed today.", `The number of shares of KO changed ${D}.`],
  ["part of one sold, two bought", [N, K2, V, LLY, XOM], "LLY and XOM are new today; what is still held shows here after the close. The number of shares of KO changed today.",
    `LLY and XOM are new ${D}; what is still held shows here ${B}. The number of shares of KO changed ${D}.`],
  ["one sold", [N, K], "V was sold today; the result is booked after the close.", `V was sold ${D}; the result shows ${B}.`],
  ["one sold, one bought", [N, K, LLY], "V was sold today; the result is booked after the close. LLY is new today; what is still held shows here after the close.",
    `V was sold ${D}; the result shows ${B}. LLY is new ${D}; what is still held shows here ${B}.`],
  ["one sold and part of another", [N, K2], "V was sold today; the result is booked after the close. The number of shares of KO changed today.",
    `V was sold ${D}; the result shows ${B}. The number of shares of KO changed ${D}.`],
  ["one sold, part of another, one bought", [N, K2, LLY], "V was sold today; the result is booked after the close. LLY is new today; what is still held shows here after the close. The number of shares of KO changed today.",
    `V was sold ${D}; the result shows ${B}. LLY is new ${D}; what is still held shows here ${B}. The number of shares of KO changed ${D}.`],
  ["everything sold", [], "Every stock was sold today; the result is booked after the close.", `Every stock was sold ${D}; the result shows ${B}.`],
  ["everything sold, two bought", [LLY, XOM], "3 stocks were sold today; the result is booked after the close. LLY and XOM are new today; what is still held shows here after the close.",
    `3 stocks were sold ${D}; the result shows ${B}. LLY and XOM are new ${D}; what is still held shows here ${B}.`],
];
const FRESH = ["2026-12-16T20:58:00Z", "2026-12-16T20:58:20Z"], OLD = ["2026-12-16T20:58:00Z", "2026-12-20T17:44:00Z"], NONE = ["", "2026-12-16T20:58:20Z"];
const TABLE = STATES.flatMap(([name, held, today, later]) => ([["fresh", FRESH, today], ["of an earlier day", OLD, later], ["missing", NONE, null]] as const).map(([r, [ts, now], words]) => [name, r, held, ts, now, words] as const));

describe("sold x bought x part of one x the engine's row", () => {
  it.each(TABLE)("%s, the row %s: one set of figures, and the words for it", async (_n, kind, held, ts, now, words) => {
    at(now);
    const l = ts ? row(held, ts) : null, o = over(l), b = heldBook(BOOK, l), moved = words !== null;
    // what the pages must show: the row's figures where it differs (or is of today), else the booked close
    const by = moved || kind === "fresh", stocks = moved ? held.length : 3, pot = by ? l!.equity_venue : POT0, invested = by ? held.reduce((a, [s, q]) => a + q * NOW_PX[s], 0) : sum(CLOSE);
    expect(soldSince(b)).toBe(words);
    if (!moved) expect(b).toBe(BOOK);
    else {
      expect(cents(b.invested! + b.cash!)).toBe(cents(b.equity!)); expect(cents(b.equity!)).toBe(cents(pot)); expect(cents(b.invested!)).toBe(cents(invested));
      expect(b.positions.every((p) => held.some(([s, q]) => s === p.symbol && q === p.qty))).toBe(true); expect(b.positions.length + b.now!.bought.length).toBe(held.length);
      // the account's live prices know neither the sale's proceeds nor what was paid: they are not used
      const by_ = Object.fromEntries(b.positions.map((p) => [p.symbol, { qty: p.qty, price: 1, prevClose: 1 }]));
      expect(liveBook(b, { at: Date.now(), by: by_ }, o)).toBeNull(); expect(extendedView(b, null, Date.parse("2026-12-16T22:00:00Z"))).toEqual({ state: "hidden" });
    }
    const p = potLive(RUN, o, BOOK, SERIES), day = runDay(RUN, o, BOOK, SERIES)!, f = shellFacts({ run: RUN, o, book: BOOK, link, stored: false, failed: false });
    expect(cents(p.pot)).toBe(cents(pot));
    expect(cents(day.usd)).toBe(cents(by ? pot - POT0 : POT0 - 10_100)); expect(day.label).toBe(kind === "fresh" ? "today" : moved ? D : "on Tue 15 Dec");
    expect(cents(investedShare(b, p, o)!.share * p.pot)).toBe(cents(invested)); if (moved) expect(investedShare(b, p, o)!.at).toBe("now");
    expect(holding(b)).toMatchObject({ stocks }); expect(cents(holding(b)!.invested)).toBe(cents(moved ? invested : sum(CLOSE)));
    expect(f.stops.n).toBe(stocks); expect(holdingsLine(f.stops)).toBe(stocks ? `It keeps no stop order at the broker for the ${stocks} stock${stocks > 1 ? "s" : ""} it holds: the rule sells ${stocks > 1 ? "them" : "it"} by its list, at its weekly decision.` : "It holds no stocks now.");

    await draw(<Live />, o);
    expect(page()).toContain(money(pot)); expect(page()).toContain(`${Math.round(invested / pot * 100)}% invested, ${100 - Math.round(invested / pot * 100)}% cash`);
    expect(page()).toContain(stocks ? `Holding ${stocks}` : "No stocks now"); if (words) expect(page()).toContain(words);
    if (stocks) expect(page()).not.toMatch(/No stocks/);
    expect(page()).not.toMatch(/bought since then|at the last close,|NaN|undefined/);

    await draw(<Positions />, o, BOOK, "/positions");
    expect(page()).toContain(stocks ? `Portfolio${stocks} open · ${money(invested)} invested` : "Portfolio0 open"); if (words) expect(page()).toContain(words);
    const cell = (name: string) => [...document.querySelectorAll("tfoot tr")].find((r) => r.querySelector("th")!.textContent === name)?.querySelectorAll("td")[1]?.textContent ?? null;
    if (b.positions.length) {
      expect(cell("Total")).toBe(money(invested)); expect(cell("Cash")).toBe(money(pot - invested));
      expect(cell("Bought since the last close")).toBe(moved && b.now!.bought.length ? money(b.now!.bought.reduce((a, x) => a + x.qty * NOW_PX[x.symbol], 0)) : null);
    }
    expect(document.querySelector(".ring svg")?.getAttribute("aria-label")).toContain(`${Math.round(invested / pot * 100)}% invested, ${money(invested)}`);
    // the Closed list says only what was sold
    await draw(<Positions />, o, BOOK, "/positions?show=closed");
    expect(page()).not.toMatch(/bought/); if (words?.includes("the result")) expect(page()).toContain(words.split(". ")[0]);
  });

  it.each(STATES)("%s: once that day's close is booked the row of that day says nothing more", (_n, held) => {
    at("2026-12-16T21:20:00Z");
    const l = row(held, "2026-12-16T20:58:00Z"), b = book(held.map(([s, q, a]): S => [s, q, a, NOW_PX[s]]), "2026-12-16", l.multi_day.cash_ledger);
    expect(heldBook(b, l)).toBe(b); expect(soldSince(b)).toBeNull();
    expect(potLive(RUN, over(l), b, SERIES)).toMatchObject({ source: "book", from: { kind: "close", session: "2026-12-16" } }); expect(cents(b.cash! + b.invested!)).toBe(cents(b.equity!));
    if (!held.length) expect(noHoldings(b, false).title).toBe("No stocks at the last close");
  });
});

describe("the edges of it", () => {
  it("orders still under way with nothing held at that minute: never 'nothing held'", () => {
    at("2026-12-16T20:53:20Z");
    const b = heldBook(BOOK, row([], "2026-12-16T20:53:00Z", ["LLY"]));
    expect(noHoldings(b, false)).toEqual({ title: "Holdings", line: "3 stocks were sold today; the result is booked after the close. Orders were still open at 15:53 ET." });
    expect(holdingsLine(shellFacts({ run: RUN, o: over(row([], "2026-12-16T20:53:00Z", ["LLY"])), book: BOOK, link, stored: false, failed: false }).stops)).toBe("");
  });
  it("the first buys after a close in cash", () => {
    at(FRESH[1]);
    const cash = book([], "2026-12-15", POT0), l = { ...row([LLY], FRESH[0]), equity_venue: POT0, equity_shadow: POT0 }, b = heldBook(cash, l);
    expect(noHoldings(b, false)).toEqual({ title: "Holding 1", line: "LLY is new today; what is still held shows here after the close." });
    expect(cents(b.invested! + b.cash!)).toBe(cents(POT0)); expect(heldBook(cash, row([], FRESH[0]))).toBe(cash);
  });
  it("a split is no trade: the shares and the close's mark follow it, and nothing is said to be bought", () => {
    at(FRESH[1]);
    const l = row(CLOSE, FRESH[0]); l.multi_day.positions[0] = { ...l.multi_day.positions[0], qty: 30, avg_cost: 14.874, mark: 16.3 };
    const b = heldBook(BOOK, l);
    expect(b.positions[0]).toMatchObject({ qty: 30, avgCost: 14.874 }); expect(b.positions[0].mark).toBeCloseTo(16.236, 9); expect(soldSince(b)).toBeNull();
  });
  it("a close in between that was never booked: the day of the trade is not claimed", () => {
    at("2026-12-17T16:00:00Z");
    expect(soldSince(heldBook(BOOK, row([N, K, LLY], "2026-12-17T15:59:00Z")))).toBe("V was sold since the close of Tue 15 Dec; the result shows once the next close is booked. LLY is new since the close of Tue 15 Dec; what is still held shows here once the next close is booked.");
  });
  it("the questions: 'at the last close' is always the close's own book, 'now' only a fresh row with nothing under way", () => {
    const ask = (held: S[], ts: string, now: string, settling: string[] = []) => { at(now); const a = askHeld(BOOK, row(held, ts, settling), new Date(now)); return flattenWords({ stocks: a.held!.stocks, value: a.held!.invested, since: a.since, fresh: a.fresh, started: null, now: new Date(now) }); };
    const close = "At the last close this run held 3 stocks (about $1,192). kaibo will sell everything it holds now, at the market price.";
    expect(ask([N, K, V], FRESH[0], FRESH[1]).what).toBe(close); // 15:58 ET, nothing seen yet
    expect(ask([LLY, XOM], FRESH[0], FRESH[1])).toMatchObject({ what: "kaibo will sell all 2 stocks (about $1,272) at the market price.", confirm: "Sell all 2 and end the run" });
    expect(ask([LLY], "2026-12-16T20:53:00Z", "2026-12-16T20:53:20Z", ["XOM"])).toMatchObject({ what: close, confirm: "Sell everything and end the run" });
    expect(ask([LLY, XOM], OLD[0], OLD[1]).what).toBe(close); // the Mac is off since: more may have filled at that close
    expect(ask([], FRESH[0], FRESH[1])).toMatchObject({ what: "This run holds no stocks now.", when: "", confirm: "End the run" });
    expect(ask([N, K], "2026-12-16T15:00:00Z", "2026-12-16T17:00:00Z").what).toBe("kaibo will sell all 2 stocks (about $912) at the market price."); // sold at 10:00 ET, no send since
  });
});
