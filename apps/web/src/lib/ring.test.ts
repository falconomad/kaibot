import { describe, expect, it } from "vitest";
import { type Slice, type RingLook, RING, RING_COLOURS, inFilter, mixSlices, piecePath, ringCentre, ringSentence, ringSlices, shareText, sliceAt, sliceShape } from "./ring";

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
    // a whole ring has no gap: an outer and an inner circle
    expect(piecePath(0, 360, 80, 118, 8, 4, true).match(/M/g)).toHaveLength(2);
    const cash = ringSlices([], 100, 100); whole(cash); expect(ringCentre(cash, null, 100)).toMatchObject({ title: "Invested", pct: 0, amount: "$0.00" });
  });
  it("30 stocks in one sector are one piece, all named, largest first", () => {
    const s = ringSlices(Array.from({ length: 30 }, (_, i) => st(`S${i}`, 100 + i)), 500, 3935); whole(s);
    expect(s).toHaveLength(2); expect(s[0].stocks).toHaveLength(30); expect(s[0].stocks[0]).toBe("S29");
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
    expect(sliceAt(s, 230, 130)).toBe("XLK"); expect(sliceAt(s, 130, 230)).toBe("XLV"); expect(sliceAt(s, 60, 60)).toBe("cash");
    expect(sliceAt(s, 130, 132)).toBe("centre"); expect(sliceAt(s, 259, 1)).toBeNull(); expect(sliceAt(s, 259, 1, true)).toBe("XLK");
  });
  it("says it in one sentence", () => {
    expect(ringSentence(s, 100)).toBe("The pot by sector: 75% invested, $75.00. Technology 50%, Health care 25%, Cash 25%.");
    expect(ringCentre(s, "XLV", 100)).toMatchObject({ key: "XLV", title: "Health care", pct: 25, amount: "$25.00", limit: null }); expect(shareText(0.4)).toBe("<1%");
  });
  it("glides from the old angles to the new; draws from the top; a picked slice moves out along its middle", () => {
    const b = ringSlices([st("NVDA", 25), st("LLY", 50, "XLV")], 25, 100), mid = mixSlices(s, b, 0.5);
    expect(mid[0].to).toBeCloseTo(135); expect(mixSlices(s, b, 1)).toBe(b); expect(mixSlices([], b, 0)[0].to).toBe(0);
    expect(sliceShape(s[1], { open: 0.4, slices: s, lift: {} }, false).d).toBe(""); expect(sliceShape(s[0], { open: 0.25, slices: s, lift: {} }, false).d).not.toBe("");
    expect(sliceShape(s[0], { open: 1, slices: s, lift: { XLK: 1 } }, false)).toMatchObject({ x: 0, y: 0 });
  });
});

describe("the pieces (the owner's new look, 22 Dec 2026)", () => {
  const nums = (d: string) => [...d.matchAll(/-?\d+(?:\.\d+)?/g)].map((m) => Number(m[0]));
  /** Every end point of the path's parts. */
  const points = (d: string) => [...d.matchAll(/(?:M|L|A[\d.]+,[\d.]+ 0 [01] [01] )(-?[\d.]+),(-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
  const inside = (d: string, look: { inner: number; outer: number }) => points(d).every(([x, y]) => { const r = Math.hypot(x - RING.c, y - RING.c); return r > look.inner - 0.05 && r < look.outer + 0.05; });
  it.each([[0, 7], [0, 40], [100, 280], [0, 340], [353, 360]])("from %s to %s: stays in the ring, and its sides keep half the gap", (from, to) => {
    const d = piecePath(from, to, 80, 118, 8, 4); expect(d).not.toBe(""); expect(nums(d).every(Number.isFinite)).toBe(true);
    expect(inside(d, RING)).toBe(true);
    // the start side's two points stand 2 from the line of the angle it starts at
    const a = (from * Math.PI) / 180, side = points(d).slice(-3, -1).map(([x, y]) => (x - RING.c) * Math.cos(a) + (y - RING.c) * Math.sin(a));
    for (const s of side) expect(s).toBeCloseTo(2, 1);
  });
  it("a piece too thin for a gap and a corner is not drawn, never a broken shape", () => { expect(piecePath(0, 2, 80, 118, 8, 4)).toBe(""); expect(piecePath(10, 10, 80, 118, 8, 4)).toBe(""); });
  it("another look is other numbers", () => {
    const slim: RingLook = { ...RING, inner: 102, outer: 118, corner: 8, gap: 5 }, out: RingLook = { ...RING, inner: 74, corner: 13, growOut: 0, growIn: 0, lift: 7 }, s = ringSlices([st("NVDA", 50), st("LLY", 25, "XLV")], 25, 100);
    for (const look of [slim, out]) expect(inside(sliceShape(s[1], { open: 1, slices: s, lift: {} }, false, look).d, look)).toBe(true);
    expect(sliceShape(s[0], { open: 1, slices: s, lift: { XLK: 1 } }, false, out)).toMatchObject({ x: 7 });
  });
  it("every slice there can be has its two colours", () => {
    for (const k of ["XLK", "XLC", "XLY", "XLP", "XLV", "XLF", "XLI", "XLE", "XLU", "XLRE", "XLB", "other", "cash"]) expect(RING_COLOURS[k]).toHaveLength(2);
  });
  it("a picked sector stands beside its limit; cash and Other have none", () => {
    const s = ringSlices([st("LLY", 37, "XLV"), st("A", 10, null)], 53, 100);
    expect(ringCentre(s, "XLV", 100, 40)).toMatchObject({ limit: "limit 40%", near: true }); expect(ringCentre(s, "XLV", 100, 60)).toMatchObject({ near: false });
    for (const k of ["cash", "other", null]) expect(ringCentre(s, k, 100, 40).limit).toBeNull();
  });
});
