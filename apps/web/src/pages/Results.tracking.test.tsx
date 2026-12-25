// #1363 / #1291 "Against the test" and #1290 "Download" (lane bff2): each state from seeded answers. S7-23 (#1679): Results
// no longer shows "Against the test" (Rule › Evidence has it), and the downloads are a row that opens a sheet.
import { describe, expect, it, vi } from "vitest";
import type { Overview } from "../lib/api";
import { type SeriesPoint, parseBook } from "../lib/book";
import { Results } from "./Results";
import { AgainstTest, AgainstTestCard } from "../components/AgainstTest";
import { DownloadBlock, DownloadCard } from "../components/Download";
import { parseTracking } from "../lib/tracking";
import { ctxFor, emptyOverview, paperRun, render, replayRun, text } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const run = paperRun({ started_on: "2026-12-01", amount_usd: 100_000 });
const sessions = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"];
const series: SeriesPoint[] = sessions.map((s, i) => ({ session: s, closeEquity: 100_000 + i * 50, marked: true, exposure: 0.5 }));
const overview: Overview = { ...emptyOverview(run), daily: sessions.map((s) => ({ session: s, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0.001, trades: 0 })) };
const ctx = ctxFor(run, { overview });
const TRACK = { rule: "trend_momentum", computed_at: "2026-12-04T00:00:00+00:00", tolerance_bp: 10, verdict: "not_judged",
  reason: "3 of 20 sessions so far.", compared: 3, newer_sessions: 0, mean_abs_bp: 48.3,
  sessions: [{ session: "2026-12-01", live_ret: 0.001, replay_ret: 0.002, diff_bp: -10 }, { session: "2026-12-03", live_ret: 0.004, replay_ret: 0.001, diff_bp: 30 },
    { session: "2026-12-04", live_ret: -0.002, replay_ret: 0.003, diff_bp: -50 }] };
const STATEMENT = { month: "2026-12", from: "2026-12-01", to: "2026-12-31", closed: false, months: ["2026-12"], sessions: 4, first: "2026-12-01",
  last: "2026-12-04", start_usd: 100_000, end_usd: 100_150, deposits_usd: 0, withdrawals_usd: 0, pnl_usd: 150, realized_usd: 0, dividends_usd: 0,
  held_change_usd: 150, fees_usd: 0, bought_usd: 5000, sold_usd: 0, spy_ret: 0.004, same_spy_ret: 0.0015, check: { reconciles: true, diff_usd: 0 },
  breaks: [], cash_check: { diff_usd: 0 }, fills: [{ ts: "2026-12-01T20:50:00Z", session: "2026-12-01", symbol: "XOM", side: "buy", qty: 50, px: 100 }],
  corporate_actions: [] };
const base = [{ key: ["equity_series", run.id], data: series }, { key: ["md-sold", run.id, 200], data: [] }];

describe("Against the test (#1363, #1291)", () => {
  it("S7-23: not on Results, even with a report (it is on Rule › Evidence)", () => {
    const t = text(render(<Results />, { ctx, seeds: [...base, { key: ["tracking", run.id], data: TRACK }] }));
    expect(t).not.toContain("Against the test");
  });
  it("hidden while there is no report (function not applied, or no_data)", () => {
    for (const data of [null, { verdict: "no_data", sessions: [] }]) {
      const t = text(render(<AgainstTest run={run} />, { ctx, seeds: [{ key: ["tracking", run.id], data }] }));
      expect(t).not.toContain("Against the test");
    }
  });
  it("shown with a report: verdict, gap, the chart with the replay, the page's date", () => {
    const html = render(<AgainstTest run={run} />, { ctx, seeds: [{ key: ["tracking", run.id], data: TRACK }] });
    const t = text(html);
    expect(t).toContain("Against the test");
    expect(t).toContain("Not judged yet. 3 of 20 sessions so far.");
    expect(t).toContain("Average gap 0.48% a day over 3 trading days (allowed: 0.10%).");
    expect(t).toContain("Same rule replayed");
    expect(t).toMatch(/From the report of Fri 4 Dec/);
    expect(html).toContain("data-band");
  });
  it("never on a replay", () => {
    const r = replayRun();
    const t = text(render(<AgainstTest run={r} />, { ctx: ctxFor(r), seeds: [{ key: ["tracking", r.id], data: TRACK }] }));
    expect(t).not.toContain("Against the test");
  });
  it("an old report says so", () => {
    const t = text(render(<AgainstTestCard t={parseTracking(TRACK)!} start={100_000} now={new Date("2026-12-14T12:00:00Z")} />));
    expect(t).toContain("From the report of Fri 4 Dec, 10 days old. The weekly report is late.");
  });
});

const dl = (seeds: { key: unknown[]; data: unknown }[]) => render(<DownloadBlock run={run} series={series} />, { ctx, seeds });
describe("Download (#1290)", () => {
  it("Results ends with the statement and the newest month's files, each in a sheet (S7-23; clean-up, 22 Dec 2026)", () => {
    const month = { key: ["statement", run.id, null], data: STATEMENT };
    // the files come in once what stands above them has its height: nothing moves (owner, 24 Dec 2026)
    expect(text(render(<Results />, { ctx, seeds: [...base, month] }))).not.toContain("CSV files");
    const html = render(<Results />, { ctx, seeds: [...base, month, { key: ["results-orders", run.id, "2026-12-01"], data: { rows: [], complete: true } },
      { key: ["book", run.id], data: parseBook({ session: "2026-12-04", mtm: { equity: 100_150 }, positions: [] }, 1) }] });
    for (const b of ["Download December 2026 so far", "See the statement Any month", "CSV files Statement, fills, pot by day"]) expect(text(html)).toContain(b);
    expect(html.match(/<button type="button" class="lc-row" aria-haspopup="dialog"/g)).toHaveLength(2);
    expect(text(html)).not.toContain("Adds up to the ledger");
  });
  it("the month's statement, its check, and the three files", () => {
    const t = text(dl([{ key: ["statement", run.id, null], data: STATEMENT }]));
    expect(t).toContain("December 2026 so far · 4 sessions");
    expect(t).toContain("Adds up to the ledger to the cent.");
    for (const b of ["Statement (CSV)", "Fills (CSV) · 1", "Pot by day (CSV)"]) expect(t).toContain(b);
  });
  it("before the migration: says the statement is not available, the pot by day still downloads", () => {
    const html = dl([{ key: ["statement", run.id, null], data: null }]);
    expect(text(html)).toContain("The monthly statement is not available yet.");
    expect(html).toMatch(/<button type="button">Pot by day \(CSV\)<\/button>/);
  });
  it("a month that does not add up names the session", () => {
    const t = text(dl([{ key: ["statement", run.id, null],
      data: { ...STATEMENT, check: { reconciles: false, diff_usd: 20 }, breaks: [{ session: "2026-12-03", diff_usd: 20 }] } }]));
    expect(t).toContain("Does not add up to the ledger: $20.00 differs (the start value of 2026-12-03 is not the close before).");
  });
});

describe("R1-WEBSITE-4: \"so far\" is only of a run that goes on", () => {
  it.each([[run, true], [{ ...run, status: "ended", ended_on: "2026-12-04" }, false], [replayRun({ id: run.id }), false]])("%#", (r, says) => {
    const x = r as typeof run, ctx = ctxFor(x, { overview: { ...overview, run: x } }), seeds = [{ ...base[0], data: series.slice(0, 3) }, base[1], { key: ["statement", run.id, null], data: STATEMENT }];
    const page = text(render(<Results />, { ctx, seeds })), card = text(render(<DownloadCard run={x} series={series} />, { ctx, seeds }));
    expect(page).toContain("1–3 Dec"); expect(card).toContain("December 2026");
    expect([/so far/.test(page), /so far/.test(card)]).toEqual([says, says]);
  });
});
