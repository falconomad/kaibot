import { describe, expect, it } from "vitest";
import { type Slice, arcPath, inFilter, mixSlices, ringCentre, ringSentence, ringSlices, shareText, sliceAt, sliceShape } from "./ring";

const st = (symbol: string, value: number, sector: string | null = "XLK") => ({ symbol, value, sector });
const whole = (s: Slice[]) => { expect(s[0].from).toBe(0); expect(s.at(-1)!.to).toBe(360); s.slice(1).forEach((x, i) => expect(x.from).toBeCloseTo(s[i].to, 9)); };

describe("the ring's slices", () => {
  it("sectors in a fixed order, whatever their size, then cash; the slices close the ring", () => {
    const a = ringSlices([st("PG", 10, "XLP"), st("LLY", 50, "XLV"), st("NVDA", 20)], 20, 100), b = ringSlices([st("PG", 60, "XLP"), st("LLY", 10, "XLV"), st("NVDA", 10)], 20, 100);
    expect(a.map((s) => s.key)).toEqual(["XLK", "XLP", "XLV", "cash"]); expect(b.map((s) => s.key)).toEqual(a.map((s) => s.key));
    whole(a); whole(b);
    expect(a[0].to).toBeCloseTo(72); expect(a[0].pct).toBe(20);
  });
  it("one stock and no cash is a whole ring; all cash too", () => {
    const one = ringSlices([st("NVDA", 100)], 0, 100); whole(one); expect(one).toHaveLength(1);
    expect(arcPath(0, 360).match(/M/g)).toHaveLength(2);
    const cash = ringSlices([], 100, 100); whole(cash); expect(ringCentre(cash, null, 100)).toMatchObject({ title: "Invested", pct: 0, amount: "$0.00" });
  });
  it("30 stocks: a hairline between two that have room, none where they would run together", () => {
    const s = ringSlices(Array.from({ length: 30 }, (_, i) => st(`S${i}`, 100 - i)), 500, 3065); whole(s);
    expect(s[0].stocks).toHaveLength(30); expect(s[0].cuts).toHaveLength(29);
    const tiny = ringSlices([st("A", 5000), ...Array.from({ length: 20 }, (_, i) => st(`T${i}`, 1))], 0, 5020);
    expect(tiny[0].cuts.length).toBeLessThan(3);
  });
  it("a sector of 1% is still seen, and says 1%", () => {
    const s = ringSlices([st("NVDA", 80), st("XOM", 1, "XLE")], 19, 100); whole(s);
    expect(s[1].to - s[1].from).toBeCloseTo(7); expect(s[1].pct).toBe(1);
    whole(ringSlices(["XLK", "XLC", "XLY"].map((k, i) => st(k, i + 1, k)), 100000, 100006));
  });
  it("no sector codes, or an unknown one: Other; more invested than the pot, or nothing readable: no crash", () => {
    expect(ringSlices([st("A", 10, null), st("B", 10, "constructor")], 0, 20).map((s) => [s.key, s.name])).toEqual([["other", "Other"]]);
    whole(ringSlices([st("A", 300)], 0, 100));
    expect(ringSlices([], 0, 100)).toEqual([]); expect(ringSlices([st("A", 1)], 1, 0)).toEqual([]); expect(ringSlices([st("A", 0)], null, 10)).toEqual([]);
    expect(inFilter("other", null)).toBe(true); expect(inFilter("XLK", "XLV")).toBe(false); expect(inFilter(null, "XLV")).toBe(true);
  });
});
describe("the finger, the words and the motion", () => {
  const s = ringSlices([st("NVDA", 50), st("LLY", 25, "XLV")], 25, 100);
  it("finds the slice under a point", () => {
    expect(sliceAt(s, 195, 110)).toBe("XLK"); expect(sliceAt(s, 110, 190)).toBe("XLV"); expect(sliceAt(s, 50, 50)).toBe("cash");
    expect(sliceAt(s, 110, 112)).toBe("centre"); expect(sliceAt(s, 219, 1)).toBeNull(); expect(sliceAt(s, 219, 1, true)).toBe("XLK");
  });
  it("says it in one sentence", () => {
    expect(ringSentence(s, 100)).toBe("The pot by sector: 75% invested, $75.00. Technology 50%, Health care 25%, Cash 25%.");
    expect(ringCentre(s, "XLV", 100)).toEqual({ key: "XLV", title: "Health care", pct: 25, amount: "$25.00" }); expect(shareText(0.4)).toBe("<1%");
  });
  it("glides from the old angles to the new; draws from the top; a picked slice moves out along its middle", () => {
    const b = ringSlices([st("NVDA", 25), st("LLY", 50, "XLV")], 25, 100), mid = mixSlices(s, b, 0.5);
    expect(mid[0].to).toBeCloseTo(135); expect(mixSlices(s, b, 1)).toBe(b); expect(mixSlices([], b, 0)[0].to).toBe(0);
    expect(sliceShape(s[1], { open: 0.4, slices: s, lift: {} }, false).d).toBe(""); expect(sliceShape(s[0], { open: 0.25, slices: s, lift: {} }, false).d).not.toBe("");
    expect(sliceShape(s[0], { open: 1, slices: s, lift: { XLK: 1 } }, false)).toMatchObject({ x: 5, y: 0 });
  });
});
