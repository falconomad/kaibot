// W4-01 (#1184): the Report page's day, from the ledger and the multi-day path's fills. kb_report's `day.pnl` is
// daily_result's realised P&L only: on 10 Dec 2026 it read $0.00 while the pot fell $1,465.50, and "No trades this
// session" stood on 4 Dec beside more than 50 fills. Pure: unit-tested in reportday.test.ts.
import type { Report, TapeItem } from "./api";
import type { SeriesPoint } from "./book";

type Fill = Extract<TapeItem, { kind: "fill" }>;
const etDay = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" });
/** The New York session date (yyyy-mm-dd) of a timestamp, or null for one that is no time. */
export const etSession = (iso: string | null | undefined) => {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? etDay.format(new Date(t)) : null;
};

/** kb_tape's `p_before` that ends a session: 06:00 UTC the next calendar day (01:00 or 02:00 in New York). */
export const tapeBefore = (session: string) => {
  const d = new Date(session + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10) + "T06:00:00Z";
};

/** The multi-day path's fills of one session (the broker's fill time when sent, else the booking time), oldest first. */
export function dayFills(items: TapeItem[] | null | undefined, session: string): Fill[] {
  return (items ?? []).filter((i): i is Fill => i.kind === "fill" && i.source === "multi_day")
    .filter((f) => etSession(etSession(f.filled_at) ? f.filled_at : f.ts) === session)
    .sort((a, b) => Date.parse(a.filled_at ?? a.ts) - Date.parse(b.filled_at ?? b.ts));
}

export interface DayResult {
  /** The pot's change that day: close minus the close before (marked to market) when the ledger has the day. */
  pnl: number; pct: number; start: number | null;
  /** Realised P&L that day (sales), as daily_result books it. */
  realised: number;
  /** true when `pnl` is the ledger's mark-to-market change; false when only the realised figure is known. */
  marked: boolean;
}
export function dayResult(r: Pick<Report, "session" | "day" | "start_equity">, series: SeriesPoint[] | null | undefined): DayResult {
  const realised = r.day?.pnl ?? 0;
  const pts = series ?? [];
  const at = r.session ? pts.find((p) => p.session === r.session) : undefined;
  const before = r.session ? pts.filter((p) => p.session < r.session!).at(-1)?.closeEquity ?? null : null;
  const start = before ?? r.start_equity ?? null;
  if (at && start !== null && start > 0) {
    const pnl = Math.round((at.closeEquity - start) * 100) / 100;
    return { pnl, pct: (pnl / start) * 100, start, realised, marked: true };
  }
  return { pnl: realised, pct: start ? (realised / start) * 100 : 0, start, realised, marked: false };
}
