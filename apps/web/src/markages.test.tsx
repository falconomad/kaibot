// W6-4 (#1578), W6-5 (#1579) and the web half of E36-10 (#1592): every price and pot on screen carries its own age.
// - W6-5: /api/marks sends each held stock's own last trade time; a stock with no trade yet today is shown at the last
//   close with no "today"; one whose last trade is older than 5 minutes says "as of HH:MM ET"; neither reads as live.
// - E36-10: a streamed price never makes a stock younger than its own trade time says.
// - W6-4: after the close, the engine's old minute row as the pot says "As of 10:00 ET · today's close not booked yet".
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { type Book, holdingView, markNote, parseBook } from "./lib/book";
import { QUIET_MS, liveBook, markOf, parseMarks, type Marks } from "./lib/marks";
import { applyStream, mergeStream, parseStream } from "./lib/stream";
import { bookFreshness, engineRowAge, holdingsFreshness, quietMarks } from "./lib/freshness";
import { DayChange } from "./components/Marks";
import type { Overview } from "./lib/api";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const SESSION = "2026-11-18";
const pos = (symbol: string, qty: number, mark: number) => ({ rule: "trend_momentum", symbol, qty, avg_cost: mark, mark, last: mark, opened_session: SESSION, dividends: 0, stop: null });
const BOOK: Book = parseBook({ run_id: 7, session: SESSION, mtm: { ts: "2026-11-18T21:05:00Z", cash: 90000, invested: 3000, equity: 93000, equity_reported: 93000 },
  positions: [pos("AAA", 10, 100), pos("BBB", 10, 200)] }, 7);
const NOW = Date.parse("2026-11-19T17:40:04Z"); // Thursday, 12:40 ET
const ov = { today: { trades: 0, pnl: 0 } } as Pick<Overview, "today">;
const mk = (by: Marks["by"], at = NOW - 2_000): Marks => ({ at, by });

describe("W6-5: /api/marks' per-stock trade time, as the page reads it", () => {
  it("keeps each stock's own trade time and previous session; an older function (no as_of) stands on the read's time", () => {
    const m = parseMarks({ available: true, as_of: "2026-11-19T17:40:00Z", positions: [
      { symbol: "AAA", qty: 10, price: 101, prev_close: 100, as_of: "2026-11-19T17:10:00Z", prev_session: SESSION },
      { symbol: "BBB", qty: 10, price: 202, prev_close: 200 }] }, NOW, "Thu, 19 Nov 2026 17:40:02 GMT")!;
    expect(m.by.AAA.at).toBe(NOW - (Date.parse("2026-11-19T17:40:02Z") - Date.parse("2026-11-19T17:10:00Z")));
    expect(m.by.AAA.prevSession).toBe(SESSION);
    expect(m.by.BBB.at).toBeUndefined();
  });

  it("a stock with no trade yet today is at the last close: no change today, nothing added to the pot", () => {
    const l = liveBook(BOOK, mk({ AAA: { qty: 10, price: 103, prevClose: 99, at: Date.parse("2026-11-18T20:59:00Z") },
      BBB: { qty: 10, price: 201, prevClose: 200, at: NOW - 3_000 } }), ov, NOW)!;
    expect(l.by.AAA).toMatchObject({ price: 100, prevClose: null, closeOnly: true });
    expect(l.dayPnl).toBeCloseTo(10, 9); // BBB's +1 x 10 only: yesterday's AAA move is not today's
    const v = holdingView(BOOK.positions[0], BOOK, markOf(l, "AAA"));
    expect(v.dayPct).toBeNull();
    expect(v.note).toBe("no trade yet today");
  });

  it("a trade today older than 5 minutes keeps its price and says its time; a fresh one says nothing", () => {
    const old = Date.parse("2026-11-19T15:02:00Z"); // 10:02 ET
    const l = liveBook(BOOK, mk({ AAA: { qty: 10, price: 101, prevClose: 100, at: old }, BBB: { qty: 10, price: 201, prevClose: 200, at: NOW - QUIET_MS + 1_000 } }), ov, NOW)!;
    expect(l.by.AAA.quietAt).toBe(old);
    expect(l.by.BBB.quietAt).toBeUndefined();
    expect(l.dayPnl).toBeCloseTo(20, 9);
    expect(holdingView(BOOK.positions[0], BOOK, markOf(l, "AAA")).note).toBe("as of 10:02 ET");
    expect(holdingView(BOOK.positions[1], BOOK, markOf(l, "BBB")).note).toBeNull();
    expect(markNote(null)).toBeNull();
  });

  it("the rows' line says how many prices are not live, even while the poll itself is", () => {
    const l = liveBook(BOOK, mk({ AAA: { qty: 10, price: 101, prevClose: 100, at: NOW - 20 * 60_000 }, BBB: { qty: 10, price: 201, prevClose: 200, at: Date.parse("2026-11-18T20:00:00Z") } }), ov, NOW)!;
    const f = holdingsFreshness({ live: l, fresh: { kind: "live", at: NOW - 2_000 } }, SESSION, true, NOW - 2_000, NOW);
    expect(f?.text).toBe("1 not traded yet today (at the last close), 1 with no trade for over 5 min: their prices are not live");
    expect(quietMarks({ X: {} })).toBeNull();
  });

  it("the row shows the note with or without a change today", () => {
    expect(renderToStaticMarkup(<DayChange pct={1.5} note="as of 10:02 ET" />)).toContain("as of 10:02 ET");
    expect(renderToStaticMarkup(<DayChange pct={null} note="no trade yet today" />)).toContain("no trade yet today");
    expect(renderToStaticMarkup(<DayChange pct={1.5} />)).not.toContain("as of");
  });
});

describe("E36-10 (web): a relayed price is never fresher than its own trade", () => {
  const poll = mk({ AAA: { qty: 10, price: 101, prevClose: 100, at: NOW - 20 * 60_000 } });
  it("without per-price times, the streamed price is used but the stock keeps the poll's trade time", () => {
    const s = parseStream({ as_of: "2026-11-19T17:40:03Z", feed: "iex", prices: { AAA: 101.5 } }, NOW - 500)!;
    expect(applyStream(poll, s, NOW)!.by.AAA).toMatchObject({ price: 101.5, at: NOW - 20 * 60_000 });
  });
  it("with a time, the stock is as old as that time; an older one than the poll's is not used", () => {
    const s = parseStream({ as_of: "2026-11-19T17:40:03Z", feed: "iex", prices: { AAA: 101.5 }, times: { AAA: "2026-11-19T17:39:50Z" } }, NOW - 500)!;
    expect(applyStream(poll, s, NOW)!.by.AAA).toMatchObject({ price: 101.5, at: Date.parse("2026-11-19T17:39:50Z") });
    const older = parseStream({ as_of: "2026-11-19T17:40:03Z", feed: "iex", prices: { AAA: 99 }, times: { AAA: "2026-11-19T17:00:00Z" } }, NOW - 500)!;
    expect(applyStream(poll, older, NOW)!.by.AAA.price).toBe(101);
  });
  it("a newer message without a stock's time drops the older message's time for it", () => {
    const a = parseStream({ as_of: "2026-11-19T17:40:01Z", feed: "iex", prices: { AAA: 1 }, times: { AAA: "2026-11-19T17:40:00Z" } }, NOW - 900)!;
    const b = parseStream({ as_of: "2026-11-19T17:40:02Z", feed: "iex", prices: { AAA: 2 } }, NOW - 500)!;
    expect(mergeStream(a, b).times).toBeUndefined();
  });
});

describe("W6-4: after the close, an old engine row as the pot keeps its age", () => {
  const ten = Date.parse("2026-11-19T15:00:00Z"); // 10:00 ET
  it("the row is from 10:00 and it is 19:00 ET: 'As of 10:00 ET · today's close not booked yet'", () => {
    const f = bookFreshness({ kind: "engine", at: ten }, false, null, Date.parse("2026-11-20T00:00:00Z"));
    expect(f).toEqual({ state: "stale", text: "As of 10:00 ET · today's close not booked yet" });
  });
  it("a row from the last minutes before the close is the day's figure: nothing said", () => {
    expect(engineRowAge(Date.parse("2026-11-19T20:58:00Z"), Date.parse("2026-11-19T22:00:00Z"))).toBeNull();
  });
  it("an early close (13:00 ET on 27 Nov 2026) counts from its own close", () => {
    expect(engineRowAge(Date.parse("2026-11-27T17:58:00Z"), Date.parse("2026-11-27T19:00:00Z"))).toBeNull();
    expect(engineRowAge(Date.parse("2026-11-27T16:00:00Z"), Date.parse("2026-11-27T19:00:00Z"))?.text).toBe("As of 11:00 ET · today's close not booked yet");
  });
  it("before the close (a hidden tab, the first prices on their way): nothing, as before; a booked close: nothing", () => {
    expect(engineRowAge(ten, Date.parse("2026-11-19T16:00:00Z"))).toBeNull();
    expect(engineRowAge(Date.parse("2026-11-19T13:00:00Z"), Date.parse("2026-11-19T13:30:00Z"))).toBeNull();
    expect(bookFreshness({ kind: "close", session: SESSION }, false, null, Date.parse("2026-11-20T00:00:00Z"))).toBeNull();
  });
});
