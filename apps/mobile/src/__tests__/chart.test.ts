import { belowPeak, chartGeometry, niceStep, rangesFor, tick } from "@kaibot/shared/chart";

const data = [
  { session: "a", pot: 100, spy: 100, spyMatched: 100 }, { session: "b", pot: 110, spy: 105, spyMatched: 102 },
  { session: "c", pot: 99, spy: 108, spyMatched: 103 },
];

test("below peak runs from the run's start", () => {
  expect(belowPeak(data, 100).map((v) => Number(v.toFixed(2)))).toEqual([0, 0, 10]);
});

test("the three views: $ ticks in dollars, % from the start, Below peak from 0 down past the end line", () => {
  const usd = chartGeometry({ data, start: 100, view: "usd", width: 300, height: 200 });
  expect(usd.ticks.every((t) => t.label.startsWith("$"))).toBe(true);
  expect(usd.pot.startsWith("M")).toBe(true);
  const pct = chartGeometry({ data, start: 100, view: "pct", width: 300, height: 200 });
  expect(pct.ticks.some((t) => t.label === "0.0%")).toBe(true);
  const peak = chartGeometry({ data, start: 100, view: "peak", peaks: belowPeak(data, 100), endLine: 15, width: 300, height: 200 });
  expect(peak.hi).toBe(0);
  expect(peak.lo).toBeCloseTo(-16.5);
  expect(peak.spy).toBe("");
  expect(peak.endY).not.toBeNull();
});

test("the dotted line is the same amount in SPY when every point carries it", () => {
  const same = chartGeometry({ data, start: 100, view: "usd", same: true, width: 300, height: 200 });
  const full = chartGeometry({ data, start: 100, view: "usd", same: false, width: 300, height: 200 });
  expect(same.spy).not.toBe(full.spy);
});

test("steps and ticks as the web's chart", () => {
  expect(niceStep(2300)).toBe(2000);
  expect(tick(95_000, 1000)).toBe("$95k");
  expect(tick(1_250_000, 50_000)).toBe("$1.25M");
  expect(rangesFor(3)).toEqual(["ALL"]);
});
