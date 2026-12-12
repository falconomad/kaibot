import { describe, expect, it } from "vitest";
import { nearCap, sectorName, sectorWeights } from "./sectors";

const pos = (symbol: string, sector: unknown, qty: number, mark: number) => ({ rule: "r", symbol, qty, avgCost: mark, mark, priced: true, opened: null, dividends: 0, stop: null, sector });

describe("sector weights (#1331)", () => {
  it("names, never fund tickers", () => {
    expect(sectorName("XLV")).toBe("Health care");
    expect(sectorName("XLP")).toBe("Consumer staples");
    expect(sectorName("unknown")).toBe("Sector not known");
    expect(sectorName(null)).toBe("Sector not known");
    expect(sectorName("Biotech")).toBe("Biotech");
  });
  it("each sector's share of the pot, largest first, with cash and the largest stock", () => {
    const w = sectorWeights({ equity: 99, equityReported: 100_000, cash: 10_900,
      positions: [pos("A", "XLV", 100, 200), pos("B", "XLV", 110, 100), pos("PG", "XLP", 40, 147.5), pos("C", "XLF", 10, 1300)] })!;
    expect(w.sectors.map((s) => [s.name, Number(s.pct.toFixed(1)), s.stocks])).toEqual([["Health care", 31, 2], ["Financials", 13, 1], ["Consumer staples", 5.9, 1]]);
    expect(w.cashPct).toBeCloseTo(10.9, 6);
    expect(w.largest).toEqual({ symbol: "A", pct: 20 });
  });
  it("no pot, no picture; near the cap from 90% of it", () => {
    expect(sectorWeights({ equity: null, equityReported: null, cash: null, positions: [] })).toBeNull();
    expect(nearCap(36, 40)).toBe(true);
    expect(nearCap(35.9, 40)).toBe(false);
  });
});
