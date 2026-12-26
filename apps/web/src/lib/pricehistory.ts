// #1331 (charts_v1 section 4) / #1354: one stock's daily closes and 100-day average for the stock sheet. kb_price_history
// answers { points: [...] } (0072, 0076; docs/ops/results_rpc.md), read defensively (also a bare array, rows or prices), each
// row { session | date, close, sma100 | avg_100 | ma100 }. Pure: tested in pricehistory.test.tsx.
export interface PricePoint { session: string; close: number; avg: number | null }
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const num = (v: unknown) => { const n = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN; return Number.isFinite(n) ? n : null; };

export function parsePrices(raw: unknown): PricePoint[] {
  const list = Array.isArray(raw) ? raw : (obj(raw)?.points ?? obj(raw)?.rows ?? obj(raw)?.prices ?? obj(raw)?.closes);
  if (!Array.isArray(list)) return [];
  return list.slice(0, 400).flatMap((r) => {
    const o = obj(r), session = typeof (o?.session ?? o?.date) === "string" ? String(o!.session ?? o!.date).slice(0, 10) : null, close = num(o?.close);
    if (!o || !session || !/^\d{4}-\d{2}-\d{2}$/.test(session) || close === null || close <= 0) return [];
    const avg = num(o.sma100 ?? o.avg_100 ?? o.ma100 ?? o.avg100);
    return [{ session, close, avg: avg !== null && avg > 0 ? avg : null }];
  }).sort((a, b) => a.session.localeCompare(b.session));
}
