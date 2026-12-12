// #1324 (UI-06): the desktop holdings table's figures.
import { describe, expect, it } from "vitest";
import { type HoldingRow, bySector, nearestSell, sectorName, sellShort, sortRows, totals, weightText } from "./holdings";

const row = (o: Partial<HoldingRow>): HoldingRow => ({ key: o.symbol ?? "X", symbol: "X", rule: "trend_momentum", value: 100, weight: 0.1, gain: 0, gainPct: 0,
  day: null, days: 1, sector: null, sells: null, ...o });
// the recorded PG row of 12 Dec (kb_book sell_when)
const PG = [{ of: 268, met: false, code: "rank", reading: 10, threshold: 54 }, { met: false, code: "trend", reading_pct: 14.72, window_days: 100, threshold_pct: 0 },
  { met: false, code: "gap", reading_pct: 5.58, window_days: 90, threshold_pct: 15 }];

describe("#1324 holdings table", () => {
  it("sector funds read as sectors", () => {
    expect(sectorName("XLV")).toBe("Health care");
    expect(sectorName("XLP")).toBe("Consumer staples");
    expect(sectorName("unknown")).toBeNull();
    expect(sectorName("Biotech")).toBe("Biotech");
  });
  it("the nearest sell reading: PG's move (5.6% of 15%) is nearer than its rank (10 of 54) or its trend (14.7% above)", () => {
    const n = nearestSell(PG);
    expect(n?.code).toBe("gap");
    expect(sellShort(n)).toBe("move 5.6% in 90 d · out past 15%");
    expect(sellShort(nearestSell([PG[1]]))).toBe("14.7% above its 100-day average · out below it");
    expect(sellShort(nearestSell([PG[0]]))).toBe("rank 10 of 268 · out past 54");
    expect(nearestSell([{ ...PG[0], reading: 50 }, PG[2]])?.code).toBe("rank"); // 4 places left of 54
    expect(nearestSell([PG[0], { ...PG[1], met: true }])?.code).toBe("trend");  // a met reading first
    expect(nearestSell(null)).toBeNull();
    expect(sellShort(null)).toBe("—");
  });
  it("sorts by any figure, unknowns last either way", () => {
    const rows = [row({ symbol: "A", weight: 0.05, day: 1 }), row({ symbol: "B", weight: 0.2, day: null }), row({ symbol: "C", weight: 0.1, day: -2 })];
    expect(sortRows(rows, "weight", "descending").map((r) => r.symbol)).toEqual(["B", "C", "A"]);
    expect(sortRows(rows, "weight", "ascending").map((r) => r.symbol)).toEqual(["A", "C", "B"]);
    expect(sortRows(rows, "day", "ascending").map((r) => r.symbol)).toEqual(["C", "A", "B"]);
    expect(sortRows(rows, "day", "descending").map((r) => r.symbol)).toEqual(["A", "C", "B"]);
    expect(sortRows(rows, "stock", "descending").map((r) => r.symbol)).toEqual(["C", "B", "A"]);
  });
  it("the total equals the sum of the rows (the header's invested); cash is the pot less it; weights add up", () => {
    const rows = [row({ symbol: "A", value: 5537.92, gain: -89.28 }), row({ symbol: "B", value: 4916.2, gain: -111.8 })];
    const t = totals(rows, 93184.17);
    expect(t.value).toBeCloseTo(10454.12, 2);
    expect(t.cash).toBeCloseTo(82730.05, 2);
    expect((t.weight ?? 0) + (t.cashWeight ?? 0)).toBeCloseTo(1, 10);
    expect(t.gain).toBeCloseTo(-201.08, 2);
    expect(totals(rows, null).cash).toBeNull();
  });
  it("each sector's weight, largest first", () => {
    const rows = [row({ symbol: "A", value: 30, sector: "Health care" }), row({ symbol: "B", value: 10, sector: "Health care" }), row({ symbol: "C", value: 20, sector: "Energy" })];
    expect(bySector(rows, 100)).toEqual([{ sector: "Health care", weight: 0.4, n: 2 }, { sector: "Energy", weight: 0.2, n: 1 }]);
    expect(weightText(0.059)).toBe("5.9%");
    expect(weightText(null)).toBe("—");
  });
});
