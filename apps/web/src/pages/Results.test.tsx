import { describe, expect, it, vi } from "vitest";
import type { Overview, TapeItem } from "../lib/api";
import type { SeriesPoint } from "../lib/book";
import { parseBook } from "../lib/book";
import { groupFills } from "../lib/results";
import { Results } from "./Results";
import { boom, ctxFor, emptyOverview, glitches, hasAlert, hasStatus, paperRun, render, text } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const run = paperRun({ started_on: "2026-11-16", amount_usd: 100_000 });
const sessions = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27",
  "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"];
const series: SeriesPoint[] = sessions.map((s, i) => ({ session: s, closeEquity: 100_000 + (i < 10 ? i * 100 : 900 - (i - 9) * 300), marked: true, exposure: 0.6 }));
const overview: Overview = { ...emptyOverview(run), daily: sessions.map((s) => ({ session: s, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: -0.002, trades: 0 })) };
const ctx = ctxFor(run, { overview });
const fill = (o: Record<string, unknown>) => ({ kind: "fill", ts: "2026-12-09T20:59:30Z", side: "sell", qty: 8, venue_px: 301.11, shadow_px: null, fees: null,
  tag: null, symbol: "BIIB", strategy: "trend_momentum", trade_id: null, exit_reason: "gap", pnl_usd: 446.69, source: "multi_day", coid: "x1", ...o }) as TapeItem;
const tape = { rows: groupFills([fill({}), fill({ symbol: "PFE", qty: 140, venue_px: 25.02, pnl_usd: -17.4, coid: "x2", exit_reason: "rank" }),
  fill({ ts: "2026-11-18T20:59:30Z", side: "buy", symbol: "PG", qty: 10, venue_px: 150, pnl_usd: null, coid: "b1", exit_reason: null }),
  fill({ ts: "2026-11-18T20:59:30Z", side: "buy", symbol: "BIIB", qty: 8, venue_px: 245.27, pnl_usd: null, coid: "b2", exit_reason: null }),
  fill({ ts: "2026-11-18T20:59:30Z", side: "buy", symbol: "PFE", qty: 140, venue_px: 25.144, pnl_usd: null, coid: "b3", exit_reason: null })]), complete: true };
const book = parseBook({ session: "2026-12-11", mtm: { equity: 97_300 }, positions: [{ rule: "trend_momentum", symbol: "PG", qty: 10, avg_cost: 150, mark: 151.1 }] }, 1);
const seeds = [
  { key: ["equity_series", run.id], data: series }, { key: ["book", run.id], data: book }, { key: ["md-sold", run.id, 200], data: [] },
  { key: ["results-orders", run.id, "2026-11-16"], data: tape },
];

describe("Results page", () => {
  it("loading: a skeleton with a status, no figures", () => {
    const html = render(<Results />, { ctx });
    expect(hasStatus(html)).toBe(true);
    expect(text(html)).not.toContain("%");
  });

  it("no close yet: one sentence about the first close, no chart and no weeks", () => {
    const html = render(<Results />, { ctx: ctxFor(run), seeds: [{ key: ["equity_series", run.id], data: [] }] });
    const t = text(html);
    expect(t).toContain("The first results appear after the first close, Mon 16 Nov");
    expect(t).not.toContain("Week by week");
    expect(t).not.toContain("Retired day-rule pages"); // #1602: removed (owner, 17 Dec 2026)
  });

  it("N7-12 (#1675): the period comes from the address; an unknown one falls back to the default", () => {
    const at = (q: string) => render(<Results />, { ctx, seeds, path: `/results${q}`, route: "/results" });
    expect(at("?period=week")).toMatch(/aria-checked="true"[^>]*>(This|Last) week</);
    expect(at("?period=nonsense")).toMatch(/aria-checked="true"[^>]*>Since 16 Nov</);
  });

  it("since the start by default in the first weeks: figures, a row for every week, no retired day-rule fold (#1602)", () => {
    const html = render(<Results />, { ctx, seeds });
    const t = text(html);
    expect(t).toContain("Since 16 Nov · 19 sessions");
    expect(html).toMatch(/role="radiogroup" aria-label="Period"/);
    expect(html).toMatch(/aria-checked="true"[^>]*>Since 16 Nov</);
    for (const l of ["Same amount in SPY", "SPY", "Below peak", "fully invested"]) expect(t).toContain(l);
    expect(t).toContain("Run ends at 21%"); // no heartbeat: the balanced level's line (lib/model BOOK_LEVELS, tested against profiles.yaml)
    expect(t).toMatch(/\$[\d,]+ (ahead of|behind) the same amount in SPY\./);
    for (const w of ["7–11 Dec", "30 Nov–4 Dec", "23–27 Nov", "16–20 Nov"]) expect(t).toContain(w);
    expect(t).toContain("Sold BIIB ▲ +$446.69, PFE ▼ −$17.40.");
    expect(t).toContain("Bought BIIB, PFE, PG.");
    expect(t).toContain("No orders this week.");
    expect(html).toContain('aria-label="7–11 Dec: Week of 7 to 11 December, pot down');
    // phone rows: no aria-label (axe label-content-name-mismatch); the visible week words, then the spoken summary
    { const row = html.slice(html.indexOf("class=\"lc-row res-week"), html.indexOf("</button>", html.indexOf("class=\"lc-row res-week")));
      expect(row).not.toContain("aria-label"); expect(row.replace(/<!-- -->/g, "")).toMatch(/<b>7–11 Dec[^<]*<\/b><span class="sr-only">: Week of 7 to 11 December, pot down/); }
    expect(t).not.toContain("Retired day-rule pages");
    // retired concepts stay below the fold: nothing of the day pages before Week by week
    const before = t.slice(0, t.indexOf("Week by week"));
    for (const w of ["evidence", "Chapters", "Day vs stop", "Daily report card"]) expect(before).not.toContain(w);
    expect(glitches(html)).toEqual([]);
  });

  it("what helped and what hurt: shown when the stocks add up to the pot's change", () => {
    const even = series.map((p, i) => (i === series.length - 1 ? { ...p, closeEquity: 100_440.32 } : p));
    const t = text(render(<Results />, { ctx, seeds: [{ key: ["equity_series", run.id], data: even }, ...seeds.slice(1)] }));
    expect(t).toContain("What helped");
    expect(t).toMatch(/BIIB\s+sold\s+\+\$446\.72/);
    expect(t).toMatch(/PG\s+\+\$11\.00/);
    expect(t).toMatch(/What hurt\s+PFE\s+sold\s+−\$17\.36/);
  });

  it("what helped and what hurt: no stock figure when they do not add up (a fill missing)", () => {
    const t = text(render(<Results />, { ctx, seeds }));
    expect(t).toContain("The stock figures for this period do not add up to the pot's change yet");
    expect(t).not.toContain("What hurt");
  });

  it("an error on the weeks' orders shows its own card; the figures stay", () => {
    const html = render(<Results />, { ctx, seeds: [...seeds.slice(0, 3), { key: ["results-orders", run.id, "2026-11-16"], error: boom("rpc kb_results_orders failed") }] });
    expect(hasAlert(html)).toBe(true);
    expect(text(html)).toContain("The orders of each week couldn't load.");
    expect(text(html)).toContain("Same amount in SPY");
    // audit 8, round 7: orders that were not read are not "no orders", in words, for a screen reader or in the chart
    expect(text(html)).toContain("Orders not loaded.");
    expect(html).toMatch(/aria-label="7–11 Dec: Week of [^"]*, orders not loaded"/);
    expect(html).not.toMatch(/no orders/i);
    expect(html).toContain("What each stock added couldn&#x27;t load."); // not a skeleton for ever
  });
  it("orders read only in part: older weeks are not loaded, not \"no orders\"", () => {
    const part = { rows: tape.rows.filter((r) => r.session > "2026-12-01"), complete: false };
    const html = render(<Results />, { ctx, seeds: [...seeds.slice(0, 3), { key: ["results-orders", run.id, "2026-11-16"], data: part }] });
    expect(html).toMatch(/aria-label="7–11 Dec: Week of [^"]*, sold /);
    expect(html).toMatch(/aria-label="16–20 Nov[^"]*, orders not loaded"/);
    expect(html).not.toMatch(/no orders/i);
  });
  it("the weeks' orders still on their way: not \"no orders\"", () => {
    const html = render(<Results />, { ctx, seeds: seeds.slice(0, 3) });
    expect(html).toMatch(/aria-label="7–11 Dec: Week of [^"]*, orders loading"/);
    expect(html).not.toMatch(/no orders/i);
  });

  it("the end line comes from the engine's experiment row", () => {
    const beat = { process: "engine", ts: "2026-12-11T21:00:00Z", detail: { experiments: [{ strategy: "trend_momentum", label: "Experiment", level: "balanced",
      retire_drawdown_pct: 27, max_exposure_pct: 90 }] } };
    const t = text(render(<Results />, { ctx: ctxFor(run, { overview: { ...overview, heartbeat: [beat] as Overview["heartbeat"] } }), seeds }));
    expect(t).toContain("ends at 27%");
  });
});
