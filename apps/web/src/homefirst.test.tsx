// S7-15 (#1652, audit 7) and S7-17: Home's first phone screen answers "how much, up or down, and how does it look over
// time": the pot and its change, then the chart and the day's movers, then the notices (experiment, earnings, since you
// last looked). A late card below the chart moves nothing in view (the 0.13 layout shift). The SPY dividend footnote
// (45 words) is behind an "i" on Home; the invested and cash line stays in view (W-4).
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Heartbeat, Overview } from "./lib/api";
import { PotChart } from "./components/PotChart";
import { Live, loadLow } from "./pages/Home";
import { ctxFor, emptyOverview, paperRun, render } from "./pages/testkit";
import css from "./app.css?raw";
import chartSrc from "./components/PotChart.tsx?raw";
await loadLow(); // Home's second file, as on a page that has settled

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const run = paperRun({ id: 7, amount_usd: 95000 });
const hb: Heartbeat = { process: "engine", ts: new Date().toISOString(), detail: { state: "trading",
  experiments: [{ strategy: "trend_momentum", evidence: "failed_gate_b", experiment: true, label: "Experiment: failed the ten-year test",
    real_money: false, level: "balanced", decided: "2026-11-30" }] } as Heartbeat["detail"] };
const S = ["2026-11-23", "2026-11-24", "2026-11-25"];
const overview: Overview = { ...emptyOverview(run), heartbeat: [hb],
  daily: S.map((session) => ({ session, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0.001, trades: 0 })) };

describe("S7-15: the chart before the notices on Home", () => {
  it("pot, then the chart, then the movers, then the status rows; Details last", () => {
    const html = render(<Live />, { ctx: ctxFor(run, { overview }), seeds: [{ key: ["trades-all", 7], data: { total: 0, rows: [] } }] });
    const at = (s: string) => { const i = html.indexOf(s); expect(i, s).toBeGreaterThan(-1); return i; };
    expect(at('id="pot-h"')).toBeLessThan(at('data-reserve="news"')); // owner, 23 Dec 2026: the news at the top, under the pot
    expect(at('data-reserve="news"')).toBeLessThan(at('class="home-chart"'));
    expect(at('class="home-chart"')).toBeLessThan(at('class="home-notices"'));
    expect(at('class="home-cols"')).toBeLessThan(at('class="status-rows"'));
    expect(at('class="status-rows"')).toBeLessThan(at('class="home-details"'));
  });

  it("the SPY dividend footnote is behind an i on Home's chart, open on Results' chart; the invested line stays", () => {
    const data = ["2026-09-17", "2026-09-18", "2026-09-21"].map((session, i) => ({ session, pot: 95_000 + i * 100, spy: 95_000 - i * 50 }));
    const home = renderToStaticMarkup(<PotChart data={data} start={95_000} compact caption="46% invested, 54% cash" />);
    expect(home).toMatch(/<details class="chart-notes" data-note="spy-dividend"><summary>/);
    expect(home).toContain('<p class="chart-caption">46% invested, 54% cash</p>');
    expect(home.indexOf("46% invested")).toBeLessThan(home.indexOf("chart-notes"));
    const full = renderToStaticMarkup(<PotChart data={data} start={95_000} />);
    expect(full).toMatch(/<p class="chart-caption" data-note="spy-dividend">/);
  });

  it("phones: SPY fully invested is not a third legend line on Home (it is in Details); the summary is a full target", () => {
    expect(chartSrc).toContain('{same && view !== "peak" && !phone &&');
    expect(css).toMatch(/\.chart-notes > summary \{[^}]*min-height: var\(--tap\)/);
  });
});
