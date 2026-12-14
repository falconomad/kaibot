import type { Overview, Run } from "@kaibot/shared/types";

export const RUN: Run = { id: 7, created_at: "2026-11-16T12:00:00Z", amount_usd: 95_000, status: "running", end_reason: null, peak_equity: null,
  kind: "paper", label: null, level: "balanced", started_on: "2026-11-16", ended_on: null };

export const daily = (sessions: [string, number, number][]) => sessions.map(([session, pnl, spy_ret]) =>
  ({ session, pnl, pnl_venue: pnl, pnl_shadow: pnl, spy_ret, trades: 1 }));

export function overview(over: Partial<Overview> = {}): Overview {
  return { run: RUN, daily: daily([["2026-12-08", 500, 0.01], ["2026-12-09", -200, -0.005], ["2026-12-10", 300, 0.002]]),
    heartbeat: [], pending_commands: [], ledger: null, today: null, ...over };
}
/** kb_equity_series rows as the RPC sends them: marked closes with the invested share. */
export const seriesRaw = [
  { session: "2026-12-08", close_equity: 95_500, marked: true, gross: 0.5 },
  { session: "2026-12-09", close_equity: 95_300, marked: true, gross: 0.5 },
  { session: "2026-12-10", close_equity: 95_600, marked: true, gross: 0.5 },
];
