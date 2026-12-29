import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { parsePrices } from "./lib/pricehistory";
import { PriceChart } from "./components/PriceChart";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

describe("one stock's price (#1331, #1354)", () => {
  it("reads the rows defensively and in date order", () => {
    expect(parsePrices(null)).toEqual([]);
    expect(parsePrices({ rows: [{ session: "2026-12-02", close: "151.1", sma100: 149.8 }, { date: "2026-12-01", close: 150 }, { session: "x", close: 1 }, { session: "2026-12-03", close: -1 }] }))
      .toEqual([{ session: "2026-12-01", close: 150, avg: null }, { session: "2026-12-02", close: 151.1, avg: 149.8 }]);
  });
  it("reads the closes where the database puts them: `points` (0072, 0076; owner's recording, 26 Dec 2026: every stock said \"not enough closes yet\")", () => {
    expect(parsePrices({ symbol: "MCK", held: true, sessions: 90, source: "daily_close", points: [{ session: "2026-12-23", close: 1090.1, sma100: 1001.5 }, { session: "2026-12-24", close: 1092.86, sma100: 1002 }] }))
      .toEqual([{ session: "2026-12-23", close: 1090.1, avg: 1001.5 }, { session: "2026-12-24", close: 1092.86, avg: 1002 }]);
  });
  it("price in ink, the 100-day average solid in --control, the buy labelled; a table behind it", () => {
    const pts = Array.from({ length: 90 }, (_, i) => ({ session: new Date(Date.UTC(2026, 8, 2) + i * 86_400_000).toISOString().slice(0, 10), close: 150 + Math.sin(i / 5) * 4, avg: 149 + i / 90 }));
    const html = renderToStaticMarkup(<PriceChart pts={pts} mark={{ session: "2026-11-01", price: 156.02 }} />);
    expect(html).toContain('stroke="var(--ink)" stroke-width="2"');
    expect(html).toContain('stroke="var(--control)" stroke-width="1"');
    expect(html).not.toMatch(/stroke-dasharray/);
    expect(html).toContain("First bought 1 Nov · average $156.02");
    expect(html).toMatch(/100-day avg \$149\.99/);
    expect(html).toContain("Show table");
  });
  it("bought before the first close shown: no point and no date of the chart's own; the last close has its date, never \"now\" (R1-WEBSITE-6)", () => {
    const pts = Array.from({ length: 90 }, (_, i) => ({ session: new Date(Date.UTC(2026, 6, 16) + i * 86_400_000).toISOString().slice(0, 10), close: 150 + i, avg: null }));
    const draw = (session: string) => renderToStaticMarkup(<PriceChart pts={pts} mark={{ session, price: 40 }} />);
    expect(draw("2026-04-02")).not.toMatch(/bought|\$40\.00/i);
    expect(draw("2026-07-16")).toContain("First bought 16 Jul · average $40.00");
    expect(draw("2026-04-02")).toContain("$239.00 on 13 Oct");
    expect(draw("2026-04-02")).not.toContain(" now");
  });
});

it("R20, remark R1: the label has the first buy's own day, also when that day's close is missing", () => {
  const pts = ["2026-11-17", "2026-11-19", "2026-11-20"].map((session, i) => ({ session, close: 100 + i, avg: null }));  // no close of 18 Nov
  const html = renderToStaticMarkup(<PriceChart pts={pts} mark={{ session: "2026-11-18", price: 106.92 }} />);
  expect(html).toContain("First bought 18 Nov · average $106.92"); expect(html).toContain("first bought 18 Nov, average $106.92"); expect(html).not.toMatch(/irst bought 19 Nov/);
  // later than every close here: no point, no label
  expect(renderToStaticMarkup(<PriceChart pts={pts} mark={{ session: "2026-11-23", price: 106.92 }} />)).not.toMatch(/irst bought/);
});
