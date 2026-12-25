// Stakeholder, 19 Nov 2026 09:25 CET: Home's chart showed a flat blue line pinned to the top and a dotted line falling,
// with no labels. The pot had barely moved (95,000 → 95,000 → 94,997.26; 16% invested) while SPY fell about 3.5%.
// The chart now names its two lines, says where each ended and by how much, has a minimal scale on phones too, and a
// short caption while there are fewer than 5 sessions. Dataviz rules: one axis, a legend for two series, text in text
// tokens (never the series colour).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { PotChart } from "./components/PotChart";
import { changePct, chartCaption, rangesFor } from "./lib/chartwords";
import { text } from "./pages/testkit";

// the three sessions of the real run (kb_equity_series) and SPY from the same start (daily_result spy_ret)
const DATA = [
  { session: "2026-11-16", pot: 95000, spy: 95000 * (1 - 0.013967) },
  { session: "2026-11-17", pot: 95000, spy: 95000 * (1 - 0.013967) * (1 - 0.012294) },
  { session: "2026-11-18", pot: 94997.26, spy: 95000 * (1 - 0.013967) * (1 - 0.012294) * (1 - 0.009749) },
];
const { readFileSync } = (await import(/* @vite-ignore */ ["node", "fs"].join(":"))) as { readFileSync(path: URL, enc: "utf8"): string };
const css = readFileSync(new URL("./app.css", import.meta.url), "utf8");

describe("the Home chart is readable with three flat sessions", () => {
  it("change in plain percent, precise enough for a tiny move", () => {
    expect(changePct(94997.26, 95000)).toBe("−0.003%");
    expect(changePct(91648, 95000)).toBe("−3.5%");
    expect(changePct(95000, 95000)).toBe("0.0%");
    expect(changePct(95950, 95000)).toBe("+1.0%");
    expect(changePct(95400, 95000)).toBe("+0.42%");
  });
  it("a legend names both lines, with the end value and the change of each", () => {
    const t = text(renderToStaticMarkup(<PotChart data={DATA} start={95000} compact />));
    expect(t).toContain("kaibo $94,997 −0.003%");
    expect(t).toContain("SPY, same start $91,620 −3.6%"); // 95,000 × (1 − 1.40%) × (1 − 1.23%) × (1 − 0.97%)
  });
  it("the legend is shown on phones (it was hidden), its text in text tokens", () => {
    expect(css).not.toMatch(/\.potchart\.compact \.legend[^{]*\{ display: none/);
    const html = renderToStaticMarkup(<PotChart data={DATA} start={95000} compact />);
    expect(html).toMatch(/class="sw pot"/);
    expect(html).toMatch(/class="sw spy"/);
    expect(css).toMatch(/\.chart-legend \{[^}]*color: var\(--text-2\)/);
  });
  it("a minimal scale on phones: the top and bottom values and the first and last day", () => {
    const html = renderToStaticMarkup(<PotChart data={DATA} start={95000} compact />);
    const t = text(html);
    expect(html).toContain('class="chart-scale"');
    expect(t).toMatch(/\$9\dk.*\$9\dk/);
    expect(t).toContain("Mon 16 Nov");
    expect(t).toContain("Wed 18 Nov");
  });
  it("the caption while there are fewer than 5 sessions", () => {
    expect(chartCaption(3, 0.1613)).toBe("3 days so far · 16% invested, 84% cash");
    expect(chartCaption(1, null)).toBe("1 day so far");
    expect(chartCaption(3, 0.1613, false, false, true)).toBe("3 days · 16% invested, 84% cash"); // the run ended (R1-WEBSITE-4)
    expect(chartCaption(0, 0.16)).toBeNull();
    const t = text(renderToStaticMarkup(<PotChart data={DATA} start={95000} compact caption={chartCaption(3, 0.1613)} />));
    expect(t).toContain("3 days so far · 16% invested, 84% cash");
  });
  // Third audit, W-4: the line was dropped after four sessions, and on a phone nothing else said that the gap to SPY
  // comes mostly from holding cash. It stays, under the legend (the comparison a phone shows), at every width.
  it("W-4: from the fifth session on, one line says how much is invested and how much is cash", () => {
    expect(chartCaption(5, 0.16)).toBe("16% invested, 84% cash · the SPY line is fully invested");
    expect(chartCaption(9, 0.1298)).toBe("13% invested, 87% cash · the SPY line is fully invested");
    expect(chartCaption(250, 0.6)).toBe("60% invested, 40% cash · the SPY line is fully invested");
    expect(chartCaption(9, 0)).toBe("0% invested, 100% cash · the SPY line is fully invested");
    // fully invested: nothing to explain against a fully invested SPY
    expect(chartCaption(9, 1)).toBe("100% invested, 0% cash");
    expect(chartCaption(9, 1.02)).toBe("100% invested, 0% cash");
    // the share is the last booked close's while the pot on screen is today's: said
    expect(chartCaption(9, 0.1298, true)).toBe("13% invested, 87% cash at the last close · the SPY line is fully invested");
    expect(chartCaption(3, 0.1613, true)).toBe("3 days so far · 16% invested, 84% cash at the last close");
    // nothing known: no line, never a guess
    for (const v of [null, Number.NaN, -0.1]) expect(chartCaption(9, v)).toBeNull();
  });
  it("W-4: the line sits right under the legend, in the chart at every width (never in a desktop-only or a closed block)", () => {
    const nine = Array.from({ length: 9 }, (_, i) => ({ session: `2026-11-${String(16 + i).padStart(2, "0")}`, pot: 95000 + i * 20, spy: 95000 - i * 600 }));
    const html = renderToStaticMarkup(<PotChart data={nine} start={95000} compact caption={chartCaption(9, 0.1298)} />);
    expect(html).toMatch(/<\/div><p class="chart-caption">13% invested, 87% cash · the SPY line is fully invested<\/p>/);
    expect(html.indexOf("SPY, same start")).toBeLessThan(html.indexOf("chart-caption"));
    expect(html.indexOf("chart-caption")).toBeLessThan(html.indexOf("<svg"));
    // no rule hides it: not at 760 px and under, not in the compact chart
    expect(css).toMatch(/\.chart-caption \{ margin: 0 0 var\(--sp-2\); font-size: var\(--t-cap\); color: var\(--text-2\); \}/);
    expect(css.match(/\.chart-caption/g)).toHaveLength(1);
  });
  it("the fill fades from 34% at the line to 2% at the foot (COLOURS.md 5, approved 22 Dec 2026), never a flat block", () => {
    const html = renderToStaticMarkup(<PotChart data={DATA} start={95000} compact />);
    expect(html).toMatch(/<linearGradient id="kb-potfill\w*"[^>]*gradientUnits="userSpaceOnUse"/);
    const m = /<linearGradient id="kb-potfill\w*"[^>]*y1="([\d.]+)"[^>]*y2="([\d.]+)"/.exec(html)!;
    expect(Number(m[2])).toBeGreaterThan(Number(m[1]));
    expect(html).toMatch(/stop-opacity="0.34"(?:\/>|><\/stop>)<stop offset="1"[^>]*stop-opacity="0.02"/);
  });
  it("one axis: a single set of y ticks for both lines", () => {
    const html = renderToStaticMarkup(<PotChart data={DATA} start={95000} />);
    expect((html.match(/text-anchor="end" fill="var\(--slate\)" class="num axis"/g) ?? []).length).toBeGreaterThan(0);
    expect(html).not.toContain("y2-axis");
  });
  it("ranges: only those that show something different from All", () => {
    expect(rangesFor(3)).toEqual(["ALL"]);
    expect(rangesFor(7)).toEqual(["1W", "ALL"]);
    expect(rangesFor(30)).toEqual(["1W", "1M", "ALL"]);
    expect(rangesFor(100)).toEqual(["1W", "1M", "3M", "ALL"]);
  });
});
