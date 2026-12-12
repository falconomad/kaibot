// W4-01 (#1184): the Report page's day from the ledger, and the session's fills.
import { describe, expect, it } from "vitest";
import { dayFills, dayResult, etSession, tapeBefore } from "./reportday";
import type { TapeItem } from "./api";

describe("dayResult", () => {
  const series = [{ session: "2026-12-09", closeEquity: 95128.64, marked: true }, { session: "2026-12-10", closeEquity: 93663.14, marked: true }];
  it("10 Dec: close minus the close before, realised apart", () => {
    const r = dayResult({ session: "2026-12-10", start_equity: 95128.64, day: { pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: null, cash_ret: null, trades: 0 } }, series);
    expect(r.pnl).toBe(-1465.5);
    expect(r.pct).toBeCloseTo(-1.5405, 3);
    expect([r.realised, r.marked]).toEqual([0, true]);
  });
  it("the first session counts from kb_report's start; a day the ledger lacks falls back to realised, said so", () => {
    expect(dayResult({ session: "2026-12-09", start_equity: 95000, day: null }, series).pnl).toBe(128.64);
    const r = dayResult({ session: "2026-12-11", start_equity: 93663.14, day: { pnl: 12, pnl_venue: 12, pnl_shadow: 12, spy_ret: null, cash_ret: null, trades: 0 } }, series);
    expect([r.pnl, r.marked]).toEqual([12, false]);
  });
});

describe("fills of a session", () => {
  const f = (ts: string, filled_at?: string, source: string | null = "multi_day") => ({ kind: "fill", ts, filled_at, side: "sell", qty: 2,
    venue_px: 362.19, shadow_px: null, fees: null, tag: null, symbol: "TSLA", strategy: "trend_momentum", trade_id: null, exit_reason: null, pnl_usd: null, ...(source ? { source } : {}) }) as TapeItem;
  it("by New York date, broker time first; intraday fills and other days are not the multi-day path's", () => {
    const items = [f("2026-12-07T14:32:00Z"), f("2026-12-08T02:00:00Z", "2026-12-07T14:31:00Z"), f("2026-12-09T02:00:00Z"), f("2026-12-07T15:00:00Z", undefined, null)];
    expect(dayFills(items, "2026-12-07").map((x) => x.ts)).toEqual(["2026-12-08T02:00:00Z", "2026-12-07T14:32:00Z"]) // the sale at 09:31 ET (broker time) first;
    expect(etSession("2026-12-08T02:00:00Z")).toBe("2026-12-07");
    expect(tapeBefore("2026-12-31")).toBe("2027-01-01T06:00:00Z");
  });
});
