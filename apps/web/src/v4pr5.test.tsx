// v4 PR 5 (docs/design/mobile_first_v4.md, "Engine", "Go / no-go", "Report", "Trade detail") and the Activity trim.
import { describe, expect, it, vi } from "vitest";
import type { GateResp, Health as HealthResp, Heartbeat, LlmBudget, TapeItem, TradeDetail } from "./lib/api";
import { Health } from "./pages/Safety";
import { Gate } from "./pages/Gate";
import { Tape } from "./pages/Activity";
import { TradeDetailPage } from "./pages/TradeDetail";
import { ctxFor, emptyOverview, paperRun, render, text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const run = paperRun();
const now = new Date().toISOString();
const EXP = { strategy: "trend_momentum", evidence: "failed_gate_b", experiment: true, label: "Experiment: failed the ten-year test",
  real_money: false, level: "balanced", max_exposure_pct: 60, retire_drawdown_pct: 21 };
const hb: Heartbeat[] = [{ process: "engine", ts: now, detail: { state: "trading", host: "mac", account_clean: true, experiments: [EXP] } as Heartbeat["detail"] },
  { process: "watchdog", ts: now, detail: { state: "watching" } }];
const ctx = ctxFor(run, { overview: { ...emptyOverview(run), heartbeat: hb }, risk: { severity: "breach", items: ["Engine halted entries for today"] } });
const health: HealthResp = { now, heartbeat: hb, halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } };
// W6-3 (#1577): "Ready" needs kb_deadman_state's proven keys, both schedules and a recent good run
const deadmanReady = { ready: true, problems: [], keys: { verdict: "ok" }, active_jobs: 2, expected_jobs: 2,
  jobs: [{ job: "kaibot_deadman", schedule: "* 13-21 * * 1-5", active: true }, { job: "kaibot_deadman_watch", schedule: "* * * * *", active: true }],
  runs: [{ job: "kaibot_deadman_watch", status: "succeeded", message: "1 row", start: now }] };
const budget: LlmBudget = { day: "2026-11-16", day_usd: 0, month_usd: 0, state: "ok", alert: false,
  caps: { daily_soft: 1, monthly_alert: 15, monthly_hard: 20 }, calls_today: 0, open_reserved_usd: 0, by_purpose: {} };

describe("Engine: status first", () => {
  it("the status, the halt row, four safety checks, today, and Technical details behind one row", () => {
    const html = render(<Health />, { ctx, seeds: [{ key: ["health"], data: health }, { key: ["llm_budget"], data: budget },
      { key: ["deadman_state"], data: deadmanReady }] });
    // the tiles' two faces are the picture of what the button beside them says
    const t = text(html.replace(/<div class="ck-in" aria-hidden="true">.*?<\/div>/g, " "));
    // N1: the trading-state line sits under the headline (this heartbeat has no `lease`: not "Buying", said honestly)
    expect(t).toMatch(/^Safety Halted: Engine halted entries for today\. Running Trading: Holding — lease not reported · reason not reported Limit or safety halt in force Engine halted entries for today Controls /);
    // #1322: Engine is Safety: one status sentence, then the controls moved from Run & settings, before the checks
    // W-3: the row says "Running", not the heartbeat's raw `state` ("trading": the retired intraday entry window)
    expect(t).toContain("Safety checks kaibo Running OK Backup guard watching"); // S7-11: the host name is in the sheet, not on the row
    expect(t).toContain("Last-resort stop Ready");
    expect(t).toContain("Paper account Clean");
    expect(t).toContain("This run Profile: kaibo default Its safety nets are on and locked Rule The ten-year test"); // #1334 b: no day-scan row; S7-8 (#1648): no experiment row
    expect(html).toMatch(/<details class="acc"><summary><span class="acc-title">Technical details<\/span>/);
  });
});

describe("Go / no-go: the verdict first", () => {
  const st = { status: "provisional", kills: [], n_trades: 37, excluded_older_code: 0, pnl_usd: 12, mean_r_pct: null, sessions: 5, random_days: 0,
    random_missing_days: null, n_trials: 1, trades_to_go: 863,
    criteria: { trades: { value: 37, limit: 900, met: false }, t_stat: { value: 0.4, limit: 3, met: false } } };
  const resp = { latest: { id: 1, ts: now, session: "2026-11-13", bar_sha: "abcdef0123456789", fingerprint: "f00dfeed12345678", overall: "keep collecting",
    report: { generated_at: now, bar_sha: "abcdef0123456789", fingerprint: "f00dfeed12345678", frozen_since: null, overall: "keep collecting", bar: {}, kill: {},
      strategies: { dip_reversal: st } } }, history: [], random_days: 0 } as unknown as GateResp;
  it("one sentence, the trade count (no '/ 900' for the rule that books none, #885), no go-live button; each rule's bar as a checklist in an accordion", () => {
    const html = render(<Gate />, { ctx, seeds: [{ key: ["gate", 1], data: resp }] });
    const t = text(html);
    expect(t).toMatch(/^Good enough for real money\? The verdict No rule has passed the pass mark for real money yet\. Closed trades on the current code 37 (?:Sessions on the current code [^.]*?)?(?:Sessions in this run, all releases [^·]*· \d+ code versions? )?This report counts closed trades\. The rule that trades now holds stocks for weeks and books no trades in it, so it can neither pass nor fail here; real money stays barred for it \(its ten-year verdict is below\)\. The review's count starts again with each new version of kaibo; the run's own sessions are counted across them\. There is no go-live button\./);
    expect(html).toMatch(/<details class="acc"><summary><span class="acc-title"><span>Dip rule/);
    expect(t).toContain("not yet Trades on frozen code now 37 · pass mark ≥ 900");
    expect(html).toContain("How the day rules&#x27;");
    expect(html).not.toContain("<table");
  });
});

describe("Trade detail: the result first, detail in accordions", () => {
  const d = { trade: { id: 7, run_id: 1, signal_id: null, strategy: "trend_momentum", symbol: "AAPL", entry_ts: "2026-11-13T15:00:00Z",
    exit_ts: "2026-11-13T19:00:00Z", qty: 2, entry_px: 150, exit_px: 140, stop_px: 140, target_px: 170, risk_usd: 20, exit_reason: "stop", pnl_usd: -20, verdict: null },
    run, gate: null, room: null, fills: [] } as unknown as TradeDetail;
  it("why it closed, the rule with its label, stop and target; accordions for the rest, ?tab= opens one", () => {
    const at = { path: "/positions/7?tab=gate", route: "/positions/:id", seeds: [{ key: ["trade", "7"], data: d }], ctx };
    const html = render(<TradeDetailPage />, at);
    const t = text(html);
    expect(t).toContain("Why it closed stop hit");
    expect(t).toContain("Rule Trend momentum Experiment · failed the ten-year test · paper only");
    expect(t).toContain("Stop · target $140.00 · $170.00");
    expect(html).toContain('<details class="acc tfill t-cyan" open="" id="trade-gate">');
    expect(html).toMatch(/<details class="acc tfill t-cyan" id="trade-room">/);
  });
});

describe("Activity: the label once in full, no tag on every row (#1325)", () => {
  const items: TapeItem[] = [{ kind: "fill", ts: now, side: "sell", qty: 5, venue_px: 142.18, shadow_px: 142.1, fees: 0.02, tag: null, symbol: "NVDA",
    strategy: "trend_momentum", trade_id: 7, exit_reason: "target", pnl_usd: 38.2 }];
  it("S7-8 (#1648): no banner row (the header pill opens it); the list's name says it once; no tag on every row; chips on one line", () => {
    const html = render(<Tape />, { ctx, seeds: [{ key: ["tape", 1], data: items, infinite: true }] });
    expect(html).not.toContain("status-row exp");
    expect(html).not.toContain('class="row-tag"');
    expect(text(html)).not.toContain("Experiment: failed the ten-year test");
    expect(html).toContain('aria-label="Activity · Trend momentum: Experiment: failed the ten-year test"');
    expect(html).toContain('class="act-tools"');
  });
});
