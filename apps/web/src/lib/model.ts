import type { Daily, Level, Trade } from "./api";

// Mirrors config/profiles.yaml. The engine enforces these; the dashboard only displays them.
export const LEVELS: Record<Level, { name: string; risk: number; stop: number; pos: number; maxPositions: number;
  entries: number; runDd: number; strategies: string }> = {
  conservative: { name: "Steady", risk: 0.25, stop: 0.75, pos: 10, maxPositions: 3, entries: 10, runDd: 4,
    strategies: "Dip rule only (retired, switched off)" },
  balanced: { name: "Balanced", risk: 0.5, stop: 1.5, pos: 15, maxPositions: 5, entries: 20, runDd: 8,
    strategies: "Dip rule + SPY late-day rule (both retired, switched off)" },
  aggressive: { name: "Hunter", risk: 1.0, stop: 3.0, pos: 20, maxPositions: 8, entries: 30, runDd: 12,
    strategies: "Dip rule + SPY late-day rule (both retired, switched off)" },
};

/** W4-05 (#1188): the multi-day book's limits per level, mirroring config/profiles.yaml `multi_day` (levels and the
 *  trend_momentum rule: the exposure cap is the rule's max_exposure_pct, the end the smaller of the level's
 *  run_drawdown_end_pct and the rule's retire_drawdown_pct). The engine enforces these; the page shows them, and the
 *  heartbeat's figures for the run win where it sends them. model.test.ts reads profiles.yaml to keep them in step. */
export const BOOK_LEVELS: Record<Level, { capPct: number; namePct: number; names: number; sectorPct: number; endPct: number; cashPct: number }> = {
  conservative: { capPct: 30, namePct: 10, names: 30, sectorPct: 40, endPct: 13, cashPct: 1 },
  balanced: { capPct: 60, namePct: 15, names: 30, sectorPct: 40, endPct: 21, cashPct: 1 },
  aggressive: { capPct: 100, namePct: 20, names: 30, sectorPct: 40, endPct: 27, cashPct: 1 },
};

// Go-live bar (docs/decisions): fixed in advance, shown as progress, never relaxed in the UI.
export const BAR = { trades: 900, months: 3, t: 3, randomPct: 95 };

export interface Curve { session: string; pot: number; spy: number; /** today's live value, not a close */ live?: boolean;
  /** the live point's SPY is the last close, not SPY now (lib/marks.homeLine): the legend says so */ spyClose?: boolean;
  /** #719: SPY held at the pot's own invested share (lib/book.mtmCurve), from the same start. Absent when the series
   *  carries no exposure (a replay, or kb_equity_series without invested/gross). */ spyMatched?: number;
  /** #719: the share of the pot invested at this close (0..1), what the next session's matched SPY move is scaled by */
  exposure?: number;
  /** W6-6 (#1580): how many sessions up to this one had no SPY return (counted as 0%); absent when none */
  spyGap?: number;
  /** W6-6: this session's SPY return is missing (counted as 0%) */ spyMissing?: boolean }

export function curve(start: number, daily: Daily[]): Curve[] {
  let pot = start, spy = start, gap = 0;
  return daily.map((d) => {
    pot += d.pnl;
    const r = typeof d.spy_ret === "number" && Number.isFinite(d.spy_ret) ? d.spy_ret : null;
    if (r === null) gap++; // W6-6 (#1580): counted as 0%, and said on the page
    spy *= 1 + (r ?? 0);
    return { session: d.session, pot, spy, ...(gap ? { spyGap: gap } : {}), ...(r === null ? { spyMissing: true } : {}) };
  });
}

export function stats(start: number, daily: Daily[], trades: Trade[]) {
  const pnl = trades.map((t) => t.pnl_usd ?? 0);
  const n = pnl.length;
  const mean = n ? pnl.reduce((a, b) => a + b, 0) / n : 0;
  const sd = n > 1 ? Math.sqrt(pnl.reduce((a, b) => a + (b - mean) ** 2, 0) / (n - 1)) : 0;
  const wins = pnl.filter((p) => p > 0);
  const losses = pnl.filter((p) => p < 0);
  const gw = wins.reduce((a, b) => a + b, 0), gl = -losses.reduce((a, b) => a + b, 0);
  const c = curve(start, daily);
  let peak = start, maxDd = 0;
  for (const p of c) { peak = Math.max(peak, p.pot); maxDd = Math.max(maxDd, (peak - p.pot) / peak); }
  const tradingDays = daily.filter((d) => d.trades > 0);
  const end = c.length ? c[c.length - 1] : { pot: start, spy: start };
  return {
    trades: n,
    t: sd > 0 ? (mean / sd) * Math.sqrt(n) : 0,
    hitRate: n ? wins.length / n : 0,
    profitFactor: gl > 0 ? gw / gl : null,
    maxDdPct: maxDd * 100,
    months: daily.length / 21,
    netUsd: end.pot - start,
    netPct: ((end.pot - start) / start) * 100,
    spyPct: ((end.spy - start) / start) * 100,
    losingDayShare: tradingDays.length ? tradingDays.filter((d) => d.pnl < 0).length / tradingDays.length : 0,
  };
}
