// Audit 4, W4-12 (#1226): the SPY line is price only (no data the dashboard reads has SPY's dividends). It says so, and
// SPY's ex-dividend day in view (18 Dec 2026 next) carries a footnote, so its drop is not read as the pot pulling ahead.
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { PotChart } from "./components/PotChart";
import { SPY_PRICE_ONLY, isSpyExDividend, lastSpyExDividend, spyExDividend } from "./lib/spydividend";
import { isTradingDay } from "./lib/sessions";
import type { Curve } from "./lib/model";

describe("SPY's ex-dividend days", () => {
  it("the third Friday of March, June, September and December (the days SPY went ex in 2024 and 2025)", () => {
    expect([3, 6, 9, 12].map((m) => spyExDividend(2024, m))).toEqual(["2024-03-15", "2024-06-21", "2024-09-20", "2024-12-20"]);
    expect([3, 6, 9, 12].map((m) => spyExDividend(2025, m))).toEqual(["2025-03-21", "2025-06-20", "2025-09-19", "2025-12-19"]);
    expect(spyExDividend(2026, 12)).toBe("2026-12-18");
  });
  it("a market holiday on that Friday moves it to the day before: Juneteenth 2026, Good Friday 2008", () => {
    expect(spyExDividend(2026, 6)).toBe("2026-06-18");
    expect(spyExDividend(2008, 3)).toBe("2008-03-20");
  });
  it("Juneteenth on a Saturday closes that Friday too (round 21); no year's day is one the market is closed", () => {
    expect([2027, 2032, 2038].map((y) => spyExDividend(y, 6))).toEqual(["2027-06-17", "2032-06-17", "2038-06-17"]);
    for (let y = 2022; y <= 2060; y++) for (const m of [3, 6, 9, 12]) expect(isTradingDay(spyExDividend(y, m)), `${y}-${m}`).toBe(true);
  });
  it("other days and months are not", () => {
    expect(isSpyExDividend("2026-12-18")).toBe(true);
    expect(isSpyExDividend("2026-12-17")).toBe(false);
    expect(isSpyExDividend("2026-11-20")).toBe(false); // a third Friday, but not a quarter month
    expect(lastSpyExDividend(["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"])).toBe("2026-12-18");
    expect(lastSpyExDividend(["2026-12-14", "2026-12-15"])).toBeNull();
  });
});

const series = (sessions: string[]): Curve[] => sessions.map((s, i) => ({ session: s, pot: 100000 + i * 50, spy: 100000 - i * 40 }));
const strip = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("the chart says the SPY line is price only", () => {
  it("the legend's SPY entry carries it (tooltip and screen reader) at every date", () => {
    const html = renderToStaticMarkup(<PotChart data={series(["2026-12-09", "2026-12-10", "2026-12-11"])} start={100000} />);
    expect(html).toContain(`title="${SPY_PRICE_ONLY.replace(/'/g, "&#x27;")}"`);
    expect(strip(html)).toContain(", price only");
    expect(html).not.toContain('data-note="spy-dividend"');
  });
  it("on a phone's Home too, where the legend is one short line (#2011 had dropped it there)", async () => {
    vi.resetModules();
    vi.doMock("./components/useChartWidth", async (orig) => ({ ...(await orig<typeof import("./components/useChartWidth")>()), useChartWidth: () => [() => undefined, 320] }));
    try {
      const { PotChart: Phone } = await import("./components/PotChart");
      const html = renderToStaticMarkup(<Phone compact data={series(["2026-12-09", "2026-12-10", "2026-12-11"])} start={100000} />);
      expect(strip(html)).toContain("SPY, same start \u22120.08% , price only");
      expect(html).toContain(`title="${SPY_PRICE_ONLY.replace(/'/g, "&#x27;")}"`);
    } finally { vi.doUnmock("./components/useChartWidth"); vi.resetModules(); }
  });
  it("with 18 Dec in view, a footnote says that day's drop is the dividend", () => {
    const html = renderToStaticMarkup(<PotChart data={series(["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"])} start={100000} />);
    expect(html).toContain('data-note="spy-dividend"');
    expect(strip(html)).toMatch(/SPY went ex-dividend on [^:]*(?:Dec[^:]*18|18 Dec)[^:]*: its line drops by the dividend that day/);
  });
  it("not when the ex-dividend day is the range's first point (no drop is drawn into it)", () => {
    const html = renderToStaticMarkup(<PotChart data={series(["2026-12-18", "2026-12-21"])} start={100000} />);
    expect(html).not.toContain('data-note="spy-dividend"');
  });
});
