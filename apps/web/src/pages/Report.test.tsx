import { describe, expect, it, vi } from "vitest";
import type { Attribution, Evidence, Report as ReportResp, RoomAB } from "../lib/api";
import { Report } from "./Report";
import { boom, ctxFor, glitches, hasAlert, hasStatus, render, replayRun, text, zeros, type Seed } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const evidence: Evidence = { n: 0, pnl: 0, mean_r: null, sd_r: null, t: null, ci_lo: null, ci_hi: null, sessions: 0, first_session: null, by_strategy: [] };
const report: ReportResp = { session: null, sessions: [] };
const attribution: Attribution = { since: "2026-10-15T00:00:00Z", weeks: 4, n: 0, groups: [], weekly: [] };
const roomAb = { since: "2026-08-13T00:00:00Z", weeks: 13, n: 0, by_verdict: {}, by_status: {} } as unknown as RoomAB;

const keys = { evidence: ["evidence", 1], chapters: ["chapters", 1], report: ["report", 1, undefined], roomAb: ["room_ab", 1, 13], attribution: ["attribution", 1, 4] };
const empty: Seed[] = [
  { key: keys.evidence, data: evidence }, { key: keys.chapters, data: [] }, { key: keys.report, data: report },
  { key: keys.roomAb, data: roomAb }, { key: keys.attribution, data: attribution },
];
const failing = (msg: string): Seed[] => Object.values(keys).map((key) => ({ key, error: boom(msg) }));

describe("Report page states", () => {
  it("loading: every card shows a placeholder, and the evidence counter shows no zeros or verdict yet", () => {
    const html = render(<Report />);
    expect((html.match(/role="status"/g) ?? []).length).toBeGreaterThanOrEqual(5);
    expect(zeros(html)).toEqual([]);
    expect(text(html)).not.toContain("No closed trades yet.");
  });

  it("empty: each card says what is missing and when it will appear", () => {
    const html = render(<Report />, { seeds: empty });
    const t = text(html);
    expect(t).toContain("No closed trades yet.");
    expect(t).toContain("No chapters yet.");
    expect(t).toContain("No finished session yet.");
    expect(t).toContain("No agent-room sessions in this period.");
    expect(t).toContain("No closed trades in this period.");
    expect(hasStatus(html)).toBe(false);
    expect(glitches(html)).toEqual([]);
  });

  it("empty: a replay shows no chapters or room card, only its own cards", () => {
    const r = replayRun();
    const html = render(<Report />, { ctx: ctxFor(r), seeds: [
      { key: ["evidence", r.id], data: evidence }, { key: ["report", r.id, undefined], data: report }, { key: ["attribution", r.id, 4], data: attribution }] });
    expect(text(html)).toContain("Replay: these numbers come from past data");
    expect(text(html)).not.toContain("Chapters");
    expect(text(html)).not.toContain("Room vs rules-only");
    expect(hasStatus(html)).toBe(false);
  });

  it("error: each card says it couldn't load, with the server's message; no zeros stand in for the counter", () => {
    const html = render(<Report />, { seeds: failing("rpc kb_report failed") });
    const t = text(html);
    expect(hasAlert(html)).toBe(true);
    for (const what of ["The evidence counter", "The daily report card", "Room vs rules-only", "Attribution"]) expect(t).toContain(`${what} couldn't load.`);
    expect(t).toContain("Chapters aren't available yet: rpc kb_report failed");
    expect(t).not.toContain("No closed trades yet.");
    expect(zeros(html)).toEqual([]);
  });

  it("W4-01 (#1184): 10 Dec reads the pot's real change (−$1,465.50, −1.54%), realised apart; 4 Dec lists its fills", () => {
    const dec10: ReportResp = { session: "2026-12-10", sessions: ["2026-12-10", "2026-12-04"], start_equity: 95128.64, trades: [],
      day: { pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: -0.02932, cash_ret: 0, trades: 0 } };
    const series = [{ session: "2026-12-09", closeEquity: 95128.64, marked: true }, { session: "2026-12-10", closeEquity: 93663.14, marked: true }];
    const html = render(<Report />, { seeds: [...empty.filter((x) => x.key !== keys.report), { key: keys.report, data: dec10 },
      { key: ["equity_series", 1], data: series }, { key: ["report-fills", 1, "2026-12-10"], data: [] }] });
    const t = text(html);
    expect(t).toMatch(/−\$1,465\.50 · −1\.54% ?, ahead of the S&P 500, behind cash\./);
    expect(t).toMatch(/Realised from sales that day: \$0\.00/);
    expect(t).not.toContain("$0.00 · 0.00%");
    expect(t).not.toContain("that is the rules working");
    expect(t).toContain("No buys or sells this session.");

    const dec4: ReportResp = { ...dec10, session: "2026-12-04", start_equity: 95000 };
    const fill = (symbol: string, ts: string) => ({ kind: "fill", source: "multi_day", ts, side: "buy", qty: 4, venue_px: 412.15, shadow_px: null,
      fees: null, tag: null, symbol, strategy: "trend_momentum", trade_id: null, exit_reason: null, pnl_usd: null, coid: `kb1-trend_momentum-${symbol}-20261204-buy-1` });
    const tape = [fill("TSLA", "2026-12-04T20:55:00Z"), fill("AAPL", "2026-12-04T20:54:00Z"), fill("OLD", "2026-12-03T20:54:00Z")];
    const t4 = text(render(<Report />, { seeds: [...empty.filter((x) => x.key !== keys.report), { key: keys.report, data: dec4 },
      { key: ["equity_series", 1], data: [{ session: "2026-12-04", closeEquity: 95099.06, marked: true }] },
      { key: ["report-fills", 1, "2026-12-04"], data: tape }] }));
    expect(t4).toContain("Buys and sells that day (2 fills)");
    expect(t4).toContain("Bought TSLA");
    expect(t4).not.toContain("OLD");
    expect(t4).not.toContain("No trades this session");
  });
});
