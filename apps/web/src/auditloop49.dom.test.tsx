// Audit loop, rounds 49 and 50: a sale the broker refused is said on Safety and as the next step (R49-WEB-1), and after a session
// without a booked close the change is not called "today" (R49-WEB-2).
// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Overview } from "./lib/api";
import { alarmFacts } from "./lib/alarmfacts";
import { parseBook, parseSeries, potNow, sinceLabel } from "./lib/book";
import { liveBook, markOf, potLive } from "./lib/marks";
import { nextAction, type NextInput } from "./lib/nextaction";
import { refusedSales } from "./lib/refusedsales";
import { runDay } from "./lib/runday";
import { UNKNOWN_STOPS } from "./lib/stopfacts";

const refused = (session: string, sales: unknown[] = [["trend_momentum", "MSFT", "kb1-x", "asset not tradable"]], run_id = 1) =>
  ({ type: "multi_day_sale_refused", ts: `${session}T20:58:00Z`, run_id, payload: { session, sales } });
const ended = (day: string, run_id = 1) => ({ type: "session_end", ts: `${day}T21:10:00Z`, run_id, payload: { day } });

describe("R49-WEB-1: a refused sale", () => {
  it("is known until a later session has closed without another refusal", () => {
    expect(refusedSales([refused("2026-12-30"), ended("2026-12-30")], 1)).toEqual({ session: "2026-12-30", names: ["MSFT"], why: "asset not tradable" });
    expect(refusedSales([ended("2026-12-31"), refused("2026-12-31"), refused("2026-12-30")], 1)?.session).toBe("2026-12-31");
    expect(refusedSales([refused("2026-12-30"), ended("2026-12-31")], 1)).toBeNull();
    expect(refusedSales([refused("2026-12-30"), ended("2026-12-31", 2)], 1)).not.toBeNull(); // another run's session says nothing
    expect(refusedSales([refused("2026-12-30")], 1, null, "other_rule")).toBeNull();
    expect(refusedSales([refused("2026-12-30", [["a", "KO", "x", ""], ["b", "KO", "y", ""], ["a", "AMD", "z", ""]])], 1)).toEqual({ session: "2026-12-30", names: ["AMD", "KO"], why: null });
    expect(refusedSales([refused("2026-12-30")], 2)).toBeNull(); // R50-WEB-2: an earlier run's refusal is not this run's
    expect(refusedSales([refused("2026-12-30", [["a", "KO", "x", ""], ["a", "AMD", "z", ""]])], 1, ["KO"])?.names).toEqual(["KO"]); // R50-PHONE-1: AMD is sold since
    expect(refusedSales([refused("2026-12-30")], 1, [])).toBeNull();
    for (const bad of [null, [], [{ ...refused("2026-12-30"), payload: null }], [refused("2026-12-30", "x" as never)], [refused("2026-12-30", [["a"], 7])]]) expect(refusedSales(bad as never, 1)).toBeNull();
  });
  it("is a row on Safety while the stock is held, on the run in progress", () => {
    const of = (o: object = {}) => alarmFacts({ events: [refused("2026-12-30")], run: { id: 1, kind: "paper", status: "running" }, stops: { ...UNKNOWN_STOPS, known: true, n: 1, byDesign: ["MSFT"] }, ...o } as never);
    expect(of()).toMatchObject([{ key: "refused", tone: "breach", title: "The broker refused the sale of MSFT", more: "tried again next session" }]);
    expect(JSON.stringify(of()[0].body)).toContain("asset not tradable");
    expect(of({ stops: { ...UNKNOWN_STOPS, known: true } })).toEqual([]); // sold
    expect(of({ stops: UNKNOWN_STOPS })).toHaveLength(1);                 // the book was not read
    expect(of({ run: { id: 1, kind: "paper", status: "stopped" } })).toEqual([]);
    expect(of({ run: { id: 2, kind: "paper", status: "running" } })).toEqual([]);
  });
  it("is the next step, before the orders of next week", () => {
    const detail = { state: "trading", multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-12-29", exit: "list", standing: { state: "met", fill_session: "2026-12-30" } } } } };
    const next = (now: string, events: unknown[], over: object = {}) => nextAction({ run: { id: 1, kind: "paper", status: "running" }, detail, engine: { live: true, asleep: false }, calendar: null, held: 7, now: Date.parse(now), tz: "America/New_York", events, ...over } as unknown as NextInput);
    expect(next("2026-12-30T21:30:00Z", [refused("2026-12-30")])).toBe("Next: the sale of MSFT is tried again on Thu 31 Dec at 15:50 ET");
    expect(next("2026-12-31T17:00:00Z", [refused("2026-12-30")])).toBe("Next: the sale of MSFT is tried again today at 15:50 ET");
    expect(next("2026-12-31T21:30:00Z", [refused("2026-12-30"), ended("2026-12-31")])).not.toMatch(/MSFT/);
    // R50-WEB-2, R50-PHONE-1: not of a new run, and not once the stock is gone
    for (const over of [{ run: { id: 2, kind: "paper", status: "running" } }, { holds: ["KO"] }]) expect(next("2026-12-31T20:58:00Z", [refused("2026-12-30")], over)).not.toMatch(/MSFT/);
    expect(next("2026-12-31T17:00:00Z", [refused("2026-12-30")], { holds: ["KO", "MSFT"] })).toMatch(/MSFT is tried again today/);
    expect(next("2026-12-31T17:00:00Z", [])).toBe("Next: weekly orders on Wed 6 Jan 2027 at 15:50 ET");
  });
});

describe("R49-WEB-2: the change after a session without a booked close", () => {
  const run = { id: 7, kind: "paper", amount_usd: 1000 } as never;
  const raw = (session: string, equity: number, mark: number) => ({ run_id: 7, session, mtm: { ts: `${session}T21:05:00Z`, at_close: true, cash: 0, invested: equity, equity, equity_reported: equity, start_equity: 1000, prev_close_equity: 1000, dividends_to_date: 0 },
    positions: [{ rule: "trend_momentum", symbol: "KO", qty: 10, avg_cost: 90, mark, last: mark, opened_session: "2026-12-01", dividends: 0, stop: null }], exposure: { by_rule: [], market_filter: [] }, reconciled: { ok: true, ts: "", positions: {}, cash_diff: 0 } });
  const NOW = Date.parse("2026-12-29T16:16:00Z"), at = NOW - 4_000; // Tue 29 Dec, 11:16 in New York
  const marks = { at, by: { KO: { qty: 10, price: 110, prevClose: 112, at } } };
  const minute = { ts: "2026-12-29T16:15:00Z", cash: 0, positions: {}, equity_venue: 1090, equity_shadow: 1090 };
  const o = { daily: [], ledger: minute, today: { trades: 0, pnl: 0 } } as unknown as Overview;

  it("'today' only from the last trading day's close; a weekend and a holiday are no gap", () => {
    expect(sinceLabel("2026-12-28", "2026-12-29")).toBe("today");
    expect(sinceLabel("2026-12-24", "2026-12-28")).toBe("today"); // Christmas and a weekend
    expect(sinceLabel("2026-12-18", "2026-12-29")).toBe("since Fri 18 Dec");
    expect(sinceLabel("2026-12-24", "2026-12-29", "on Tue 29 Dec")).toBe("since Thu 24 Dec");
  });
  it("live: the pot says since when, a stock's own change is from the price service's last close", () => {
    const book = parseBook(raw("2026-12-18", 1000, 100), 7);
    const p = potLive(run, o, book, [], marks, new Date(NOW));
    expect([p.dayPnl, p.dayLabel]).toEqual([100, "since Fri 18 Dec"]);
    expect(markOf(liveBook(book, marks, o, NOW), "KO")!.prevClose).toBe(112);
    expect(runDay(run, o, book, [], marks, new Date(NOW))).toEqual({ usd: 100, label: "since Fri 18 Dec" });
    // no session missed: as before
    const near = parseBook(raw("2026-12-28", 1000, 100), 7);
    expect(potLive(run, o, near, [], marks, new Date(NOW)).dayLabel).toBe("today");
    expect(markOf(liveBook(near, marks, o, NOW), "KO")!.prevClose).toBe(100);
  });
  it("from the engine's own minute, and once that day is booked, also the next morning", () => {
    const book = parseBook(raw("2026-12-18", 1000, 100), 7);
    expect(potNow(run, o, book, [], new Date(NOW)).dayLabel).toBe("since Fri 18 Dec");
    const own = potLive(run, { ...o, ledger: { ...minute, multi_day: { v: 1, invested: 1090, settling: [], positions: [{ rule: "trend_momentum", symbol: "KO", qty: 10, mark: 109 }] } } } as never, book, [], null, new Date(NOW));
    expect(own.engine!.by.KO).toMatchObject({ price: 109, prevClose: null });
    const series = parseSeries([{ session: "2026-12-18", close_equity: 1000, marked: true }, { session: "2026-12-29", close_equity: 1114, marked: true }]);
    const booked = parseBook(raw("2026-12-29", 1114, 111.4), 7), quiet = { ...o, ledger: null } as unknown as Overview;
    expect(potNow(run, quiet, booked, series, new Date("2026-12-29T23:00:00Z"))).toMatchObject({ dayPnl: 114, dayLabel: "since Fri 18 Dec" });
    expect(potNow(run, quiet, booked, series, new Date("2026-12-30T13:00:00Z"))).toMatchObject({ dayPnl: 114, dayLabel: "since Fri 18 Dec" });
    const daily = parseSeries([{ session: "2026-12-28", close_equity: 1000, marked: true }, { session: "2026-12-29", close_equity: 1114, marked: true }]);
    expect(potNow(run, quiet, booked, daily, new Date("2026-12-29T23:00:00Z")).dayLabel).toBe("today");
  });
});
