// #359: the Positions page's states (loading, empty, error) and, with data, a held position with its exit kind, a
// planned at-the-close order and an order not filled at the close. Testkit only (no network, no DOM library).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Health as HealthResp, Heartbeat } from "../lib/api";
import { parseBook } from "../lib/book";
import { BookSheet, Positions } from "./Positions";
import { dayListHidden } from "../lib/portfolioview";
import { boom, ctxFor, emptyOverview, glitches, hasAlert, hasStatus, paperRun, render, replayRun, text, zeros } from "./testkit";
import { RAW_BOOK, RAW_EMPTY_BOOK } from "./testkit-book";

vi.mock("../lib/api", () => import("./testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun({ id: 7, amount_usd: 95000 });
const SESSION = "2026-11-19";
const pos = (symbol: string, over: Record<string, unknown> = {}) =>
  ({ rule: "trend_momentum", symbol, qty: 4, avg_cost: 100, mark: 101, last: 101, opened_session: "2026-11-10", dividends: 0, stop: null, ...over });
const RAW = (positions: unknown[]) => ({ run_id: 7, session: SESSION, mtm: { equity: 95000, equity_reported: 95000 }, positions,
  exposure: { gross: 0.1, overnight: 0.1, by_rule: [] }, reconciled: { ok: true, ts: "2026-11-19T21:06:00Z", positions: {}, cash_diff: 0 } });
const health = (events: unknown[]): HealthResp => ({ now: "2026-11-19T22:00:00Z", heartbeat: [], halts: [], events, pending_commands: [],
  deadman: { armed: true, jobs: [], runs: [] } } as unknown as HealthResp);
const beat = (multi_day: unknown): Heartbeat => ({ process: "engine", ts: "2026-11-19T22:10:00Z", detail: { state: "market_closed", multi_day } as never });

// a momentum holding the engine marks as having no stop by design, and a holding whose rule rests a stop at the broker
const BOOK = parseBook(RAW([pos("ABBV", { stop_state: "none_by_design", exit: "target_list" }),
  pos("NVDA", { rule: "orb", qty: 2, stop: { price: 90, state: "resting" }, stop_state: "resting", exit: "broker_stop" })]), 7);
const PLAN = { rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-11-18", fills_at_close_of: SESSION, sell: [], buy_candidates: ["AAPL"],
  skipped: [], note: null, orders: [
    { symbol: "AAPL", shares_now: 0, shares_target: 5, action: "buy", why: "rank", coid: "c1", state: "planned" },
    { symbol: "MPC", shares_now: 0, shares_target: 10, action: "buy", why: "top_rank", coid: "c2", state: "canceled" }] }] };
const UNFILLED = { type: "multi_day_unfilled", ts: "2026-11-19T21:01:00Z", run_id: 7, payload: { strategy: "trend_momentum", symbol: "MPC", side: "buy",
  qty: 10, filled: 6, left: 4, coid: "c2", session: SESSION, status: "expired", purpose: "entry", type: "market", tif: "day" } };
const ov = { ...emptyOverview(run), heartbeat: [beat({ rules: {}, exits: { trend_momentum: "target_list", orb: "broker_stop" } })] };

describe("Positions page states", () => {
  beforeEach(() => { vi.useFakeTimers({ now: new Date("2026-11-19T22:00:00Z"), toFake: ["Date"] }); });
  afterEach(() => { vi.useRealTimers(); });

  it("loading: a skeleton, and no count that reads as data", () => {
    const html = render(<Positions />, { ctx: ctxFor(run) });
    expect(hasStatus(html)).toBe(true);
    expect(zeros(html)).toEqual([]);
    expect(text(html)).not.toContain("open ·");
    expect(text(html)).not.toContain("Nothing held");
  });

  it("empty: no positions and no planned orders say so, with what to expect", () => {
    const html = render(<Positions />, { ctx: ctxFor(run), seeds: [{ key: ["book", 7], data: parseBook(RAW_EMPTY_BOOK, 7) },
      { key: ["md-plan", 7], data: null }, { key: ["health"], data: health([]) }] });
    const t = text(html);
    // #1971: before the run's first close is booked the count is not known: no "0 open", no "nothing held"
    expect(t).not.toMatch(/0 open|Nothing held|No stocks at/);
    expect(t).toContain("The stocks kaibo buys show here once this run's first close is booked."); // S7-13: no retired day rule
    expect(html).not.toMatch(/next-close|book-strip/);
    expect(hasStatus(html)).toBe(false);
    expect(glitches(html)).toEqual([]);
  });

  it("#1971: a booked close all in cash: 'no stocks' as of that close, not now", () => {
    const t = text(render(<Positions />, { ctx: ctxFor(run), seeds: [{ key: ["book", 7], data: parseBook({ ...RAW_BOOK, positions: [], mtm: { equity: 5000, cash: 5000, invested: 0 } }, 7) }, { key: ["md-plan", 7], data: null }, { key: ["health"], data: health([]) }] }));
    expect(t).toContain("0 open at the last close");
    expect(t).toContain("No stocks at the last close. Stocks bought since then show here once the next close is booked.");
  });

  it("error: the book's error with a retry, and never 'nothing held' or '0 open' under it", () => {
    const html = render(<Positions />, { ctx: ctxFor(run), seeds: [{ key: ["book", 7], error: boom() }, { key: ["md-plan", 7], error: boom() },
      { key: ["health"], error: boom() }] });
    const t = text(html);
    expect(hasAlert(html)).toBe(true);
    expect(t).toContain("The stocks in the pot couldn't load.");
    expect(t).toContain("permission denied for function");
    expect(t).toContain("Try again");
    expect(t).not.toContain("Nothing held");
    expect(zeros(html)).toEqual([]);
    expect(glitches(html)).toEqual([]);
  });

  it("with data: held positions with their exit kind, a planned order and an unfilled order at the close", () => {
    const html = render(<Positions />, { ctx: ctxFor(run, { overview: ov }), seeds: [{ key: ["book", 7], data: BOOK },
      { key: ["md-plan", 7], data: PLAN }, { key: ["health"], data: health([UNFILLED]) }] });
    const t = text(html);
    expect(t).toContain("Portfolio 2 open");
    expect(html).toMatch(/<b>ABBV<\/b>/);
    expect(html).toMatch(/<b>NVDA<\/b>/);
    // one stop needed (NVDA's, in place), ABBV sold by its rule's list: all is well, so Portfolio says nothing about it
    expect(html).not.toMatch(/book-strip|Safety stops/);
    expect(t).toContain("At the close of Thu 19 Nov");
    expect(t).toMatch(/AAPL Buy 5 shares .*not filled/);
    expect(t).toContain("MPC 4 shares not filled · expired at the close 6 of 10 bought");
    expect(glitches(html)).toEqual([]);
  });

  it("a missing stop and books that differ are an alert under the holdings, each only when it is wrong", () => {
    const page = (data: typeof BOOK) => render(<Positions />, { ctx: ctxFor(run, { overview: ov }), seeds: [{ key: ["book", 7], data },
      { key: ["md-plan", 7], data: null }, { key: ["health"], data: health([]) }] });
    const differ = { ts: "2026-11-18T21:05:00Z", ok: false, cashDiff: null, diffs: [{ symbol: "ABBV", ledger: 4, broker: 3 }] } as typeof BOOK.reconciled;
    const noStop = BOOK.positions.map((p) => (p.symbol === "NVDA" ? { ...p, stop: null } : p));
    const strip = (html: string) => text(/<div class="book-strip" role="alert">.*?<\/div>/.exec(html)?.[0] ?? "");
    const books = page({ ...BOOK, reconciled: differ }), stops = page({ ...BOOK, positions: noStop });
    expect(strip(books)).toMatch(/Books Problem: ABBV: 4 shares here, 3 shares at the broker/);
    expect(strip(books)).not.toContain("Safety stops");
    expect(strip(stops)).toMatch(/Safety stops Problem: 0 of 1 in place · NVDA missing/);
    expect(strip(stops)).not.toContain("Books");
    expect(books.indexOf('aria-label="Open now"')).toBeLessThan(books.indexOf("book-strip"));
  });

  it("the holding's sheet: no stop by design is not a missing stop", () => {
    const abbv = BOOK.positions.find((p) => p.symbol === "ABBV")!;
    const o = { kind: "book" as const, symbol: "ABBV", p: abbv, value: 404, gain: 4 };
    const t = text(render(<BookSheet o={o} b={BOOK} exp={null} exits={{ trend_momentum: "target_list" }} />));
    expect(t).toContain("Safety stop at the broker none by design: the rule sells by its list at a close");
    expect(t).not.toContain("places it again");
    // a rule that needs a stop and has none still says it is placed again
    const lost = { ...abbv, rule: "orb", stopState: "missing", exit: "broker_stop" };
    const t2 = text(render(<BookSheet o={{ ...o, p: lost }} b={BOOK} exp={null} exits={{}} />));
    expect(t2).toContain("none: kaibo places it again");
  });

  it("W4-07 (#1221): no empty day-trade list under closed positions; it stays when there is nothing else, or rows", () => {
    expect(dayListHidden(0, 0, 0, 4)).toBe(true);
    expect(dayListHidden(0, 0, 0, 0)).toBe(false);
    expect(dayListHidden(3, 3, 0, 4)).toBe(false);
    expect(dayListHidden(0, 12, 1, 4)).toBe(false);
  });

  it("Closed lists closed trades only: one still open is left out, and is not counted", () => {
    const r = paperRun();
    const t = (id: number, symbol: string, exit_ts: string | null) => ({ id, run_id: r.id, signal_id: null, strategy: "trend_momentum", symbol, entry_ts: "2026-11-13T15:00:00Z", exit_ts, qty: 4,
      entry_px: 231.4, exit_px: null, stop_px: 196.7, target_px: null, risk_usd: 138.8, exit_reason: exit_ts ? "stop" : null, pnl_usd: exit_ts ? -20 : null, verdict: null });
    const html = text(render(<Positions />, { path: "/positions?show=closed", route: "/positions", ctx: ctxFor(r), seeds: [
      { key: ["trades", r.id, 0], data: { total: 2, rows: [t(2, "NVDA", null), t(1, "JPM", "2026-11-13T19:00:00Z")] } }] }));
    expect(html).toContain("JPM");
    expect(html).not.toMatch(/NVDA|· open ·|2 total/);
  });

  it("a replay: its trades load, are empty, or fail with a retry", () => {
    const r = replayRun();
    expect(hasStatus(render(<Positions />, { ctx: ctxFor(r) }))).toBe(true);
    const empty = text(render(<Positions />, { ctx: ctxFor(r), seeds: [{ key: ["trades", r.id, 0], data: { total: 0, rows: [] } }] }));
    expect(empty).toContain("No trades in this replay.");
    const err = render(<Positions />, { ctx: ctxFor(r), seeds: [{ key: ["trades", r.id, 0], error: boom() }] });
    expect(hasAlert(err)).toBe(true);
    expect(text(err)).toContain("Trades couldn't load.");
    expect(text(err)).toContain("Try again");
  });
});

describe("S7-19 (#1655): the phone rows' sort", () => {
  it("by value keeps the booked order; Today and Since bought put the largest first and a missing figure last", async () => {
    const { phoneOrder } = await import("../lib/portfolioview");
    const rows = [{ s: "A", value: 300, gain: -5, day: 1 }, { s: "B", value: 200, gain: 20, day: null }, { s: "C", value: 100, gain: 3, day: 4 }];
    expect(phoneOrder(rows, "value").map((r) => r.s)).toEqual(["A", "B", "C"]);
    expect(phoneOrder(rows, "gain").map((r) => r.s)).toEqual(["B", "C", "A"]);
    expect(phoneOrder(rows, "day").map((r) => r.s)).toEqual(["C", "A", "B"]);
  });
});

describe("S7-19: the company's short name on a phone row", () => {
  it("drops the legal form", async () => {
    const { shortName } = await import("../lib/companies");
    expect(shortName("NVDA")).toBe("NVIDIA");
    expect(shortName("XOM")).toBe("Exxonmobil");
    expect(shortName("JPM")).toBe("JPMorgan Chase");
    expect(shortName("LLY")).toBe("Eli Lilly");
    expect(shortName("ZZZQ")).toBeNull();
  });
});
