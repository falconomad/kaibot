// #229 follow-ups on PR #247's shapes (migration 0020, heartbeat multi_day.book_line). Every field optional.
import { describe, expect, it, vi } from "vitest";
import appCss from "./app.css?raw";
import posCss from "./pages/positions.css?raw";
const css = appCss + "\n" + posCss; // Portfolio's own rules load with its chunk
import { Positions } from "./pages/Positions";
import { planView, rowHas, sheetOf } from "./lib/activityview";
import { day } from "./lib/fmt";
import { bookLine, lineText, parsePlan, parseSold, reasonText, readingsAsOf, rowTag, sectorText, sellWhen, soldQtyText } from "./lib/multiday";
import { ctxFor, emptyOverview, paperRun, render, text } from "./pages/testkit";
import { etToday } from "./lib/derive";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const today = etToday();
const planRaw = { rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-11-17", fills_at_close_of: today, decides: true,
  sell: [{ symbol: "XOM", why: "rank" }], buy_candidates: ["AAPL"],
  orders: [{ symbol: "XOM", shares_now: 2, shares_target: 0, action: "sell", why: "rank", coid: "c1", state: "working" },
    { symbol: "NVDA", shares_now: 3, shares_target: 5, action: "resize", why: null, coid: null, state: "planned" },
    { symbol: "AAPL", shares_now: 1, shares_target: 4, action: "buy", why: "rank", coid: "c2", state: "working" },
    { symbol: "BAD", action: "launch" }], skipped: 1, note: null }] };

it("audit 8, round 13: before the sizing the decision names its sales; it never says that it sells nothing", () => {
  const [p] = parsePlan({ rules: [{ ...planRaw.rules[0], fills_at_close_of: "2026-12-30", orders: [] }] });
  expect(planView(p).line).toBe("sell XOM · may buy AAPL · orders at the close of Wed 30 Dec");
});

describe("R6-APP-1: a decision shows as soon as it is taken, whatever it holds", () => {
  const NOTE = "sized at 09:00 ET on the fill session"; // kb_multiday_plan, before the send
  const plan = (over: object) => parsePlan({ rules: [{ ...planRaw.rules[0], decided_at: "2026-12-30T03:00:00Z", decided_after_close_of: "2026-12-29", fills_at_close_of: "2026-12-30", sell: [], buy_candidates: [], orders: [], note: NOTE, ...over }] })[0];
  const words = (p: ReturnType<typeof plan>) => sheetOf({ kind: "plan", p, ts: p.decidedAt! }, new Date("2026-12-30T20:30:00Z")).text.map((t) => t.t).join(" ");
  it("sells none, may buy one: the row and the sheet name it, and a search finds it", () => {
    const p = plan({ buy_candidates: ["NEE"] });
    expect(planView(p).line).toBe("sell none · may buy NEE · orders at the close of Wed 30 Dec");
    expect(rowHas({ kind: "plan", p, ts: "x" }, "NEE")).toBe(true);
    expect(words(p)).toContain("May buy, best first, as far as places and cash allow: NEE."); expect(words(p)).toContain("just before the orders go out, 10 minutes before the close");
    expect(p.note).toBeNull(); // the database's "09:00 ET" is not when the sizes are worked out
  });
  it("no name at all: nothing to sell or buy, and orders are neither promised nor ruled out", () => {
    expect(planView(plan({})).line).toBe("nothing to sell or buy · sizes may be adjusted at the close of Wed 30 Dec");
    expect(words(plan({}))).toContain("any orders go out at the close of Wed 30 Dec.");
  });
  it("sized, and nothing needed: said so", () => {
    expect(planView(plan({ note: null })).line).toBe("no orders at the close of Wed 30 Dec"); expect(words(plan({ note: null }))).toBe("Trend momentum decided after the close of Tue 29 Dec; it needed no orders at the close of Wed 30 Dec.");
  });
});

describe("the shapes", () => {
  it("the stop line: 'The pot is 2.2% below its peak. kaibo ends this rule if it falls 21% below its peak.', only for this run, nothing when absent", () => {
    const md = { book_line: { run_id: 1, equity: 10412.5, peak: 10650, peak_ts: "x", drawdown_pct: 2.23, end_pct: 21, ended: false } };
    expect(lineText(bookLine(md, 1)!)).toBe("The pot is 2.2% below its peak. kaibo ends this rule if it falls 21% below its peak.");
    expect(bookLine(md, 2)).toBeNull();
    expect(lineText(bookLine({ book_line: { ...md.book_line, drawdown_pct: 0 } }, 1)!)).toBe("The pot is at its peak. kaibo ends this rule if it falls 21% below its peak.");
    expect(lineText(bookLine({ book_line: { ...md.book_line, ended: true } }, 1)!)).toBe("The pot fell 21% below its peak: kaibo ended this rule.");
    for (const bad of [undefined, {}, { book_line: { equity: 1 } }]) expect(bookLine(bad, 1)).toBeNull();
  });
  it("sell readings in words; a met one is flagged", () => {
    const r = sellWhen([{ code: "rank", reading: 41, threshold: 100, of: 503, met: false },
      { code: "trend", reading_pct: -5.5, threshold_pct: 0, window_days: 100, met: true },
      { code: "gap", reading_pct: 7.2, threshold_pct: 15, window_days: 90, met: false }, { code: "?" }, null]);
    expect(r.map((x) => [x.met, x.text])).toEqual([
      [false, "Ranked 41 of 503: sells when outside the top 100"],
      [true, "5.5% below its 100-day average: sells when below it"],
      [false, "Largest daily move 7.2% in 90 days: sells after one over 15%"]]);
    expect(sellWhen(undefined)).toEqual([]);
  });
  it("W4-08 (#1223): the readings carry the decision they were read at, said with its date", () => {
    const r = sellWhen([{ code: "rank", reading: 10, threshold: 54, of: 268, met: false, as_of: "2026-12-08" }]);
    expect(r[0].asOf).toBe("2026-12-08");
    expect(readingsAsOf(r)).toBe("as of the decision after the close of Tue 8 Dec");
    expect(readingsAsOf(sellWhen([{ code: "rank", reading: 10, threshold: 54, met: false }]))).toBeNull();
  });
  it("the plan: orders and their state; row tags; a bad order is dropped", () => {
    const plans = parsePlan(planRaw), send = plans[0].fillsAt!;
    expect(plans[0].orders.map((o) => [o.symbol, o.state])).toEqual([["XOM", "working"], ["NVDA", "planned"], ["AAPL", "working"]]);
    expect(rowTag(plans, "trend_momentum", "XOM", send)).toBe("Selling tonight");
    expect(rowTag(plans, "trend_momentum", "NVDA", send)).toBe("Adding 2 tonight");
    // audit 8, round 13: the evening before the send day it is not "tonight"
    expect(rowTag(plans, "trend_momentum", "XOM", "2026-01-02")).toBe(`Selling on ${day(send)}`);
    expect(rowTag(plans, "trend_momentum", "MSFT", send)).toBeNull();
    expect(parsePlan(null)).toEqual([]);
  });
  it("sold holdings and their reason in words; sector 'unknown' reads as not known", () => {
    const s = parseSold([{ rule: "trend_momentum", symbol: "XOM", opened_session: "2026-11-18", closed_session: "2026-12-09", qty: 2, avg_cost: 116.2,
      exit_px: 113.1, pnl_usd: -6.2, dividends: 0, days_held: 21, reason: "rank_below_cutoff" }, { symbol: "X" }]);
    expect(s.map((x) => [x.symbol, x.pnl, x.days, reasonText(x.reason)])).toEqual([["XOM", -6.2, 21, "fell out of the top ranks"]]);
    expect([sectorText("unknown"), sectorText(""), sectorText(null), sectorText("Energy")]).toEqual([null, null, null, "Energy"]);
  });
});

describe("Positions with #247's data", () => {
  const book = { runId: 1, session: "2026-11-17", ts: null, cash: 1000, invested: 900, equity: 1900, startEquity: 2000, prevClose: 1890, dividends: 0, gross: 900,
    overnight: 900, byRule: [], reconciled: null, positions: [
      { rule: "trend_momentum", symbol: "XOM", qty: 2, avgCost: 116.2, mark: 115, priced: true, opened: "2026-11-10", dividends: 0, stop: { price: 100, state: "resting" } },
      { rule: "trend_momentum", symbol: "NVDA", qty: 3, avgCost: 140, mark: 150, priced: true, opened: "2026-11-10", dividends: 0, stop: { price: 130, state: "resting" } }] };
  const ov = { ...emptyOverview(run), heartbeat: [{ process: "engine", ts: new Date().toISOString(),
    detail: { multi_day: { book: "open", rules: {}, book_line: { run_id: 1, equity: 10412.5, peak: 10650, drawdown_pct: 2.23, end_pct: 21, ended: false } } } }] };
  it("shows the stop line, tonight's orders and the row tags", () => {
    const html = render(<Positions />, { ctx: ctxFor(run, { overview: ov as never }), seeds: [{ key: ["book", 1], data: book }, { key: ["md-plan", 1], data: planRaw }] });
    const t = text(html);
    expect(t).toContain("The pot is 2.2% below its peak. kaibo ends this rule if it falls 21% below its peak.");
    expect(t).toMatch(/At the close of .* XOM Sell all 2 shares · fell out of the top ranks waiting for the close/);
    expect(t).toContain("AAPL Add 3 shares · in the top ranks waiting for the close · 1 of 4 held");
    expect(html).toMatch(/<b>Exxonmobil<\/b>.*?<span class="sp-row-tag">Selling tonight<\/span>/);
    expect(html).toMatch(/<b>NVIDIA<\/b>.*?<span class="sp-row-tag">Adding 2 tonight<\/span>/);
  });
  it("before 0020 and the engine code: nothing new", () => {
    const html = render(<Positions />, { ctx: ctxFor(run), seeds: [{ key: ["book", 1], data: book }, { key: ["md-plan", 1], data: null }] });
    expect(html).not.toMatch(/sp-row-tag|nc-state|Multi-day book:/);
  });
  it("the styles keep a row's tag and the plan's lines inside a 375 px screen", () => {
    expect(css).toMatch(/\.nc-state \{ flex: none; max-width: 9em; \}/);
  });
});

describe("W4-03 (#1186): a sold holding's shares", () => {
  it("never prints 0 sh for a sale (the TSLA row of 7 Dec before migration 0067)", () => {
    expect(soldQtyText(0)).toBe("shares not booked");
    expect(soldQtyText(4)).toBe("4 shares");
    const [row] = parseSold([{ rule: "trend_momentum", symbol: "TSLA", opened_session: "2026-12-04", closed_session: "2026-12-07", qty: 4,
      avg_cost: 412.15, exit_px: 360.995, pnl_usd: -204.62, dividends: 0, days_held: 3, reason: "stop" }]);
    expect([row.closed, row.qty, row.pnl, reasonText(row.reason)]).toEqual(["2026-12-07", 4, -204.62, "safety stop"]);
  });
});
