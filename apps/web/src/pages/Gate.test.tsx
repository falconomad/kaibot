import { describe, expect, it, vi } from "vitest";
import type { GateResp } from "../lib/api";
import { Gate } from "./Gate";
import { acrossReleases } from "../lib/gateview";
import { boom, glitches, hasAlert, hasStatus, render, text, zeros } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const key = ["gate", 1];
const none: GateResp = { latest: null, history: [], random_days: 0 };
const judgedNothing: GateResp = {
  latest: { id: 1, ts: "2026-11-11T21:05:00Z", session: "2026-11-11", bar_sha: "abcdef0123456789", fingerprint: "f00dfeed12345678", overall: "keep collecting",
    report: { generated_at: "2026-11-11T21:05:00Z", bar_sha: "abcdef0123456789", fingerprint: "f00dfeed12345678", frozen_since: null, overall: "keep collecting",
      bar: {}, kill: {}, strategies: {} } },
  history: [], random_days: 0,
};

describe("Go / no-go page states", () => {
  it("loading: a skeleton", () => {
    const html = render(<Gate />);
    expect(hasStatus(html)).toBe(true);
    expect(zeros(html)).toEqual([]);
  });

  it("empty: no report yet, said in words", () => {
    const html = render(<Gate />, { seeds: [{ key, data: none }] });
    expect(text(html)).toContain("No gate report yet.");
    expect(text(html)).toContain("There is no go-live button.");
    expect(glitches(html)).toEqual([]);
  });

  it("empty: a report that judged no strategy", () => {
    const html = render(<Gate />, { seeds: [{ key, data: judgedNothing }] });
    expect(text(html)).toContain("The latest report judged no strategy");
    expect(glitches(html)).toEqual([]);
  });

  it("error: a plain sentence with the server's message and a retry", () => {
    const html = render(<Gate />, { seeds: [{ key, error: boom() }] });
    expect(hasAlert(html)).toBe(true);
    expect(text(html)).toContain("The go / no-go review couldn't load.");
    expect(text(html)).toContain("Try again");
  });
});

// Third audit, W-8 (#885): production's report of 4 Dec 2026 (kb_gate_report, read 5 Dec): the rule that trades now,
// trend momentum, with the pre-registered trade bar of 900 and no closed trades. Its card said "900 more needed before
// it can pass" and "bar ≥ 900"; the fixtures' bar of 100 hid it from livelabels.test.tsx.
const production: GateResp = {
  latest: { id: 14, ts: "2026-12-04T21:00:27Z", session: "2026-12-04", bar_sha: "c7074ce249505562", fingerprint: "54aab4a394ee75a2", overall: "keep collecting",
    report: { generated_at: "2026-12-04T21:00:27Z", bar_sha: "c7074ce249505562", fingerprint: "54aab4a394ee75a2", frozen_since: "2026-11-29T21:20:25Z",
      overall: "keep collecting", bar: { min_trades: 900, min_months: 3, t_min: 3 }, kill: { t_max: -2, min_trades: 50 },
      strategies: { trend_momentum: { status: "provisional", kills: [], n_trades: 0, excluded_older_code: 0, pnl_usd: 0, mean_r_pct: null, sessions: 4,
        random_days: 0, random_missing_days: null, n_trials: 10890, trades_to_go: 900,
        criteria: { months: { met: false, limit: 3, value: 0 }, t_stat: { met: false, limit: 3, value: 0 }, trades: { met: false, limit: 900, value: 0 },
          drawdown: { met: true, limit: 0.12, value: 0 }, random_pct: { met: null, limit: 95, value: null },
          sharpe_vs_spy: { met: false, limit: 9.205, value: 0 }, deflated_sharpe: { met: false, limit: 0.5, value: 0 } } } } } },
  history: [], random_days: 0,
};
const BAR_RECORD = /How the day rules' bar was fixed[\s\S]*?can't be edited afterwards\./g;

describe("#885 (W-8): the rule that trades now is not counted against the closed-trade bar", () => {
  it("production's report: no '900 more needed', no 'bar ≥ 900', no progress bar of trades", () => {
    const t = text(render(<Gate />, { seeds: [{ key, data: production }] }));
    expect(t).toContain("This rule holds stocks for weeks and books no closed trades in this report, so the trade count does not apply to it.");
    expect(t.replace(BAR_RECORD, "")).not.toMatch(/900|more needed|of the required trades|Trades on frozen code/);
    expect(t).toContain("Months of forward paper"); // the other criteria stay
  });

  it("a day rule (not a daily-path rule) keeps its trade count", () => {
    const day = structuredClone(production);
    const st = day.latest!.report.strategies.trend_momentum;
    day.latest!.report.strategies = { dip_reversal: st };
    const t = text(render(<Gate />, { seeds: [{ key, data: day }] }));
    expect(t).toContain("900 more needed before it can pass");
  });
});

// Audit 4, W4-06 (#1220): production's report of 11 Dec said "sessions 2" (the count starts again at each release); the
// page now also counts the run's own sessions across releases, from kb_overview's daily rows and the reports' code versions.
describe("#1220 (W4-06): the count across releases", () => {
  it("sessions on the current code beside the run's sessions over every release", () => {
    const g = structuredClone(production);
    g.history = [{ id: 14, ts: "2026-12-04T21:00:27Z", session: "2026-12-04", overall: "keep collecting", fingerprint: "54aab4a394ee75a2", status: {}, n_trades: {} },
      { id: 9, ts: "2026-11-27T21:00:00Z", session: "2026-11-27", overall: "keep collecting", fingerprint: "0ld0ld0ld0ld0ld0", status: {}, n_trades: {} }];
    const t = text(render(<Gate />, { seeds: [{ key, data: g }] }));
    expect(t).toContain("Sessions on the current code 4 (since");
    expect(t).toContain("Sessions in this run, all releases 2 since Nov 27, 2026 · 2 code versions");
  });
  it("acrossReleases: none without a report; distinct sessions and versions", () => {
    expect(acrossReleases([], [], null)).toBeNull();
    const a = acrossReleases([{ session: "2026-11-20" }, { session: "2026-11-23" }], [{ fingerprint: "a", session: "2026-11-20" }, { fingerprint: "b", session: "2026-11-23" }],
      { fingerprint: "b", report: { frozen_since: "2026-12-10", strategies: { trend_momentum: { sessions: 2 } } } });
    expect(a).toEqual({ sessions: 2, since: "2026-11-20", releases: 2, current: 2, frozenSince: "2026-12-10" });
  });
});
