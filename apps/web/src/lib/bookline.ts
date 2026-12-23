// The stop line of the multi-day book, from the engine's heartbeat (detail.multi_day.book_line; #229 item 1). Apart from the
// plan and the sold positions (lib/multiday.ts, which passes it on): the first screen needs only this. Tests: multiday.test.ts.
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const num = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN;
  return Number.isFinite(n) ? n : null;
};
const str = (v: unknown, max = 40) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);

export interface BookLine { equity: number; peak: number; drawdownPct: number; endPct: number; ended: boolean; peakTs: string | null }
export function bookLine(multiDay: unknown, runId: number): BookLine | null {
  const b = obj(obj(multiDay)?.book_line);
  const equity = num(b?.equity), peak = num(b?.peak), dd = num(b?.drawdown_pct), end = num(b?.end_pct);
  if (!b || equity === null || peak === null || dd === null || end === null || end <= 0) return null;
  if (num(b.run_id) !== null && num(b.run_id) !== runId) return null;
  return { equity, peak, drawdownPct: Math.max(0, dd), endPct: end, ended: b.ended === true, peakTs: str(b.peak_ts) };
}
