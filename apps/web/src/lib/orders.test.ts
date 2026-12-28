// #1325 (UI-07): fills grouped into orders; the 9 Dec fills of the recorded run (audit 5) give two sales with results.
import { describe, expect, it } from "vitest";
import type { TapeItem } from "./api";
import { daySummary, groupOrders, sessionOf, sharesText, summaryText } from "./orders";
import { parsePlan, parseSold } from "./multiday";

type Fill = Extract<TapeItem, { kind: "fill" }>;
const F = (ts: string, side: "buy" | "sell", qty: number, px: number, symbol: string, why: string | null, filled: string | null, coid: string | null = null): Fill =>
  ({ kind: "fill", ts, side, qty, venue_px: px, shadow_px: null, fees: null, tag: null, symbol, strategy: "trend_momentum", trade_id: null,
    exit_reason: why, pnl_usd: null, source: "multi_day", coid, filled_at: filled });
// as recorded on 12 Dec 2026 (kb_tape, no client id on these rows) and kb_book_closed
const DEC9 = [F("2026-12-09T20:51:10+00:00", "sell", 1, 300.97, "BIIB", "gap", "2026-12-09T20:50:32+00:00"),
  F("2026-12-09T20:51:10+00:00", "sell", 76, 28.38, "PFE", "rank", "2026-12-09T20:50:29+00:00"),
  F("2026-12-09T20:51:10+00:00", "sell", 7, 301.13, "BIIB", "gap", "2026-12-09T20:50:29+00:00"),
  F("2026-12-09T20:51:10+00:00", "sell", 64, 28.38, "PFE", "rank", "2026-12-09T20:50:28+00:00")];
const SOLD = parseSold([
  { qty: 9, rule: "trend_momentum", reason: "gap", symbol: "BIIB", exit_px: 301.11, pnl_usd: 446.69, avg_cost: 251.48, days_held: 21, closed_session: "2026-12-09", opened_session: "2026-11-18" },
  { qty: 140, rule: "trend_momentum", reason: "rank", symbol: "PFE", exit_px: 28.38, pnl_usd: -17.35, avg_cost: 28.5039, days_held: 21, closed_session: "2026-12-09", opened_session: "2026-11-18" }]);

describe("#1325 orders from fills", () => {
  it("9 Dec: four fills are two sales, each with its shares, average price and the closed holding's result", () => {
    const o = groupOrders(DEC9, SOLD);
    expect(o.map((x) => [x.symbol, x.side, x.qty, x.fills.length, x.pnl])).toEqual([["BIIB", "sell", 8, 2, 446.69], ["PFE", "sell", 140, 2, -17.35]]);
    expect(o[0].avgPx).toBeCloseTo((300.97 + 7 * 301.13) / 8, 6);
    expect(o[0].fills.map((f) => f.qty)).toEqual([7, 1]); // oldest fill first
    expect(o[0].session).toBe("2026-12-09");
    expect(o[0].why).toBe("gap");
  });
  it("groups by client order id when there is one, whatever the day; a day trade by its trade and side", () => {
    const a = F("2026-12-07T14:31:17Z", "sell", 2, 362.19, "TSLA", "failsafe_stop", null, "kbdm-x-TSLA-dmstop.g0");
    const b = F("2026-12-07T14:33:14Z", "sell", 2, 359.8, "TSLA", "failsafe_stop", null, "kbdm-x-TSLA-dmstop.g0");
    const c = F("2026-12-07T14:35:00Z", "sell", 1, 359.0, "TSLA", "failsafe_stop", null, "another-order");
    expect(groupOrders([a, b, c]).map((x) => [x.coid, x.qty])).toEqual([["another-order", 1], ["kbdm-x-TSLA-dmstop.g0", 4]]);
    const t1: Fill = { ...a, source: undefined, coid: null, trade_id: 7, pnl_usd: 10 }, t2: Fill = { ...b, source: undefined, coid: null, trade_id: 7, pnl_usd: 5 };
    const d = groupOrders([t1, t2]);
    expect(d).toHaveLength(1);
    expect(d[0].pnl).toBe(15); // a day trade's result from its fills
  });
  it("without a client id, fills of different days or sides are different orders; a buy has no result", () => {
    const x = F("2026-12-04T20:54:52Z", "buy", 4, 412.15, "TSLA", null, null);
    const y = F("2026-12-09T20:54:52Z", "buy", 4, 412.15, "TSLA", null, null);
    const z = F("2026-12-09T20:54:53Z", "sell", 1, 412.15, "TSLA", null, null);
    const o = groupOrders([x, y, z]);
    expect(o).toHaveLength(3);
    expect(o.find((q) => q.side === "buy")!.pnl).toBeNull();
    expect(o.find((q) => q.side === "sell")!.pnl).toBeNull(); // no closed holding that day: no result, never a guess
  });
  it("the day's summary: sold and bought, and 'all filled' only when the plan of that session says so", () => {
    const o = groupOrders(DEC9, SOLD);
    const plan = parsePlan({ rules: [{ rule: "trend_momentum", fills_at_close_of: "2026-12-09", orders: [
      { symbol: "BIIB", action: "sell", shares_now: 9, shares_target: 0, state: "filled" }, { symbol: "PFE", action: "sell", shares_now: 140, shares_target: 0, state: "filled" }] }] });
    expect(summaryText(daySummary(o, plan))).toBe("Planned orders · 2 sold, 0 bought · all filled");
    expect(summaryText(daySummary(o, []))).toBe("2 sold, 0 bought"); // no plan for that day: not called weekly
    expect(summaryText(daySummary(o, plan, 1))).toBe("Planned orders · 2 sold, 0 bought · 1 not filled at the close");
    // R69-WEB-1: "Sell everything" minutes later: the plan is filled, but one of the other sales can still be open
    const all = groupOrders([...DEC9, F("2026-12-09T20:56:00Z", "sell", 3, 100, "KO", null, null)], SOLD);
    expect(summaryText(daySummary(all, plan))).toBe("Planned orders · 3 sold, 0 bought");
  });
  it("helpers", () => {
    expect(sharesText(1)).toBe("1 share");
    expect(sharesText(9)).toBe("9 shares");
    expect(sessionOf("2026-12-10T02:00:00Z")).toBe("2026-12-09"); // 21:00 ET
  });
});
