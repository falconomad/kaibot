// Audit 8, W8-4: the current rule's page called SPY fully invested "same amount in SPY" (+1.3% beside Results' +0.7%).
import { describe, expect, it } from "vitest";
import { mtmCurve } from "./book";
import { paperRecord } from "./paperrecord";

const series = [1000, 1005, 1010].map((closeEquity, i) => ({ session: `2026-12-0${i + 1}`, closeEquity, marked: true, exposure: 0.5 }));
const daily = series.map((s, i) => ({ session: s.session, spy_ret: i ? 0.01 : 0 }));

describe("On paper so far", () => {
  it("the same amount in SPY is SPY at the pot's own invested share, the figure Results shows", () => {
    const c = mtmCurve(1000, series, daily);
    expect(paperRecord(c, 1000)).toBe("3 sessions · pot +1.0% · same amount in SPY +1.0%");
    expect(c.at(-1)!.spy).toBeCloseTo(1020.1); // fully invested: twice that
  });
  it("no invested share known: SPY is named as what it is", () => {
    expect(paperRecord(mtmCurve(1000, series.map(({ exposure: _e, ...s }) => s), daily), 1000)).toBe("3 sessions · pot +1.0% · SPY fully invested +2.0%");
  });
  it("days without a SPY figure are said", () => {
    expect(paperRecord(mtmCurve(1000, series, daily.slice(0, 2)), 1000)).toContain("S&P 500 not known for 1 day");
  });
});
