// Audit loop, round 73 (R73-WEB-2): "Cash aside" of an own rule limits what can be in stocks, as the engine counts it (risk/gate.py).
import { describe, expect, it } from "vitest";
import { capBeside, experimentsFrom } from "./lib/experiment";
import { levelCardLines, levelOptionLines, ownLimits } from "./lib/rule";

describe("cash aside", () => {
  it("the smaller of the two holds; up to 3% is every rule's reserve and stays unsaid", () => {
    expect([[100, 50], [40, 50], [60, 50], [100, 3], [100, 0], [100, null], [60, undefined], [100, 100]].map(([a, b]) => capBeside(a as number, b))).toEqual([50, 40, 50, 100, 100, 100, 60, 100]);
  });
  it("on the level card and in the Change level sheet", () => {
    const own = ownLimits({ max_exposure_pct: 100, min_cash_pct: 50 });
    expect(levelCardLines("aggressive", 100_000, null, own).invested).toBe("Up to 50% of the pot in stocks (about $50,000)");
    expect(levelOptionLines("aggressive", 100_000, own)[0]).toBe("Up to 50% of the pot in stocks (about $50,000).");
    expect(levelOptionLines("balanced", null, ownLimits({ min_cash_pct: 50 }))[0]).toBe("Up to 50% of the pot in stocks.");
    expect(levelOptionLines("conservative", null, ownLimits({ min_cash_pct: 50 }))[0]).toBe("Up to 30% of the pot in stocks.");
    for (const off of [null, 0, 3]) expect(levelCardLines("aggressive", null, null, ownLimits({ max_exposure_pct: 100, min_cash_pct: off })).invested).toBe("Up to 100% of the pot in stocks");
  });
  it("in Home's details, from the engine's own numbers", () => {
    const cap = (limits: object) => experimentsFrom({ multi_day: { limits: { rule: "own_rule", ...limits } }, experiments: [{ strategy: "own_rule", label: "Own", max_exposure_pct: 60 }] })[0].capPct;
    expect([cap({ gross_cap_pct: 100, cash_floor_pct: 50 }), cap({ gross_cap_pct: 100, cash_floor_pct: 1 }), cap({ gross_cap_pct: 30 }), cap({ cash_floor_pct: 50 })]).toEqual([50, 100, 30, 60]);
  });
});
