// W6-6 (#1580) and W6-29 (#1599): a session with no SPY return counted as 0% silently; now it is counted and said.
import { describe, expect, it } from "vitest";
import { mtmCurve } from "./lib/book";
import { curve } from "./lib/model";
import { spyGapText, vsSameText, vsSpyText } from "./lib/marks";
import { points, spyGapIn } from "./lib/results";
import { dayVerdict, dayVsBenchmarks } from "./lib/derive";
import type { Daily, Report } from "./lib/api";

const series = ["2026-12-14", "2026-12-15", "2026-12-16"].map((session) => ({ session, closeEquity: 10_000, marked: true, exposure: 0.5 }));

describe("W6-6: SPY missing for a session", () => {
  it("mtmCurve counts the sessions with no row or a null spy_ret", () => {
    const c = mtmCurve(10_000, series, [{ session: "2026-12-14", spy_ret: 0.01 }, { session: "2026-12-15", spy_ret: null }]);
    expect(c.map((p) => p.spyGap)).toEqual([undefined, 1, 2]);
    expect(c[2].spy).toBeCloseTo(10_100);
  });
  it("every session known: no gap anywhere", () => {
    const c = mtmCurve(10_000, series, series.map((p) => ({ session: p.session, spy_ret: 0 })));
    expect(c.every((p) => p.spyGap === undefined)).toBe(true);
  });
  it("model.curve counts a null spy_ret too", () => {
    const d = (session: string, spy_ret: number | null): Daily => ({ session, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret, trades: 0 });
    expect(curve(10_000, [d("2026-12-14", null), d("2026-12-15", 0.01)]).map((p) => p.spyGap)).toEqual([1, 1]);
  });
  it("the comparison names the missing days", () => {
    expect(spyGapText(0)).toBeNull();
    expect(vsSpyText(1234, "none", true, 1)).toBe("Ahead of the S&P 500 by $1,234.00 · S&P 500 not known for 1 day (counted as unchanged)");
    expect(vsSameText(-50, "none", false, 3)).toBe("Behind the same amount in SPY · S&P 500 not known for 3 days (counted as unchanged)");
    expect(vsSpyText(1234, "none")).toBe("Ahead of the S&P 500 by $1,234.00");
  });
  it("Results: the gap inside a period only", () => {
    const pts = points(10_000, series, [{ session: "2026-12-14", spy_ret: null }, { session: "2026-12-15", spy_ret: 0.01 }]);
    expect(pts.map((p) => p.spyGap)).toEqual([1, 1, 2]);
    expect(spyGapIn(pts.slice(1), pts[0])).toBe(1);
    expect(spyGapIn(pts.slice(1, 2), pts[0])).toBe(0);
  });
});

describe("W6-29: the day card with a missing SPY or cash figure", () => {
  const rep = (spy_ret: number | null, cash_ret: number | null) => ({ start_equity: 10_000,
    day: { pnl: 40, pnl_venue: 40, pnl_shadow: 40, spy_ret, cash_ret, trades: 1 } }) as unknown as Report;
  it("SPY missing: no 'ahead of the S&P 500', and its figure is null", () => {
    const b = dayVsBenchmarks(rep(null, 0.0001));
    expect(b.spyPct).toBeNull();
    expect(b.beatSpy).toBeNull();
    expect(dayVerdict(b)).toBe("ahead of cash");
  });
  it("both known: as before", () => {
    expect(dayVerdict(dayVsBenchmarks(rep(0.001, 0.0001)))).toBe("ahead of the S&P 500 and cash");
    expect(dayVerdict(dayVsBenchmarks(rep(0.01, 0.0001)))).toBe("behind the S&P 500, ahead of cash");
  });
  it("both missing: no verdict", () => {
    expect(dayVerdict(dayVsBenchmarks(rep(null, null)))).toBe("");
  });
});

describe("W6-6: the chart says which SPY days are missing", () => {
  it("each missing session is flagged on its own point", () => {
    const c = mtmCurve(10_000, series, [{ session: "2026-12-14", spy_ret: 0.01 }, { session: "2026-12-16", spy_ret: null }]);
    expect(c.map((p) => !!p.spyMissing)).toEqual([false, true, true]);
  });
});
