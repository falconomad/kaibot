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
  it("price in ink, the 100-day average solid in --control, the buy labelled; a table behind it", () => {
    const pts = Array.from({ length: 90 }, (_, i) => ({ session: new Date(Date.UTC(2026, 8, 2) + i * 86_400_000).toISOString().slice(0, 10), close: 150 + Math.sin(i / 5) * 4, avg: 149 + i / 90 }));
    const html = renderToStaticMarkup(<PriceChart pts={pts} mark={{ session: "2026-11-01", label: "Bought", price: 156.02 }} />);
    expect(html).toContain('stroke="var(--ink)" stroke-width="2"');
    expect(html).toContain('stroke="var(--control)" stroke-width="1"');
    expect(html).not.toMatch(/stroke-dasharray/);
    expect(html).toContain("Bought 1 Nov · $156.02");
    expect(html).toMatch(/100-day avg \$149\.99/);
    expect(html).toContain("Show table");
  });
});
