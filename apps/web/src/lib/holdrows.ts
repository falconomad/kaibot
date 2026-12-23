// Home's holding rows as data: which stocks, their value, their gain and today's change, and which three to show.
import { type Book, holdingView } from "./book";
import { ruleName } from "./rulenames";
import { type PricedBook, markOf } from "./marks";

export interface HoldingRowData { key: string; symbol: string; value: number; gain: number | null; to: string;
  bar: { stop: number; now: number; target: number; /** the price paid */ paid?: number } | null; sub: string | null;
  /** Today's change against the previous close, in percent: only while the prices are live (lib/marks.ts). */
  day?: number | null;
  /** W6-5 (#1579): the price is not live ("as of 10:02 ET", "no trade yet today": lib/book.markNote) */
  note?: string | null;
  /** A multi-day holding (its figures can be live); a day position's come from the engine's ledger. */
  book?: boolean }

type IntradayPos = { qty: number; fill: number | null; stop: number; target: number; status: string; last: number | null; trade_id: number };

/** Intraday positions (the ledger) and the multi-day book's stocks, biggest first. With `live` (lib/marks.liveBook) a
 *  book row's value and gain are at the price now and it carries today's change; without it they are at the close
 *  mark. The order is by the value at the booked close either way, so rows do not swap places as prices move. */
export function holdingRows(positions: Record<string, IntradayPos>, book: Book | undefined, live?: PricedBook | null): HoldingRowData[] {
  const rows: [number, HoldingRowData][] = Object.entries(positions).map(([s, p]) => {
    const now = p.last ?? p.fill, value = p.qty * (now ?? 0);
    return [value, { key: `d-${s}`, symbol: s, value, gain: p.fill !== null && p.last !== null ? (p.last - p.fill) * p.qty : null,
      to: `/positions/${p.trade_id}`, bar: now !== null && p.target > p.stop ? { stop: p.stop, now, target: p.target, ...(p.fill !== null ? { paid: p.fill } : {}) } : null,
      sub: p.status === "pending" ? "filling" : null }];
  });
  for (const p of book?.positions ?? []) {
    const v = holdingView(p, book!, markOf(live, p.symbol));
    rows.push([p.qty * p.mark, { key: `m-${p.rule}-${p.symbol}`, symbol: p.symbol, value: v.value, gain: v.gain, to: "/positions", bar: null,
      sub: `${ruleName(p.rule)}${v.days !== null ? ` · ${v.days} d` : ""}`, day: v.dayPct, note: v.note, book: true }]);
  }
  return rows.sort((a, b) => b[0] - a[0]).map((r) => r[1]);
}

/** #1332 b: the day's biggest movers, up and down, instead of the largest holdings (on a red day all three were red and
 *  said nothing): the biggest rise and the biggest fall first, then the next largest moves either way, shown from up to
 *  down. Only when every row has today's change (live prices); otherwise null and the largest holdings show, as before. */
export function movers<T extends { day?: number | null }>(rows: readonly T[], n = 3): T[] | null {
  if (rows.length <= n) return null;
  if (!rows.every((r) => typeof r.day === "number" && Number.isFinite(r.day))) return null;
  const d = (r: T) => r.day as number;
  const ups = rows.filter((r) => d(r) > 0).sort((a, b) => d(b) - d(a));
  const downs = rows.filter((r) => d(r) < 0).sort((a, b) => d(a) - d(b));
  const pick = new Set<T>([ups[0], downs[0]].filter((r): r is T => !!r));
  for (const r of [...rows].sort((a, b) => Math.abs(d(b)) - Math.abs(d(a)))) { if (pick.size >= n) break; pick.add(r); }
  return [...pick].slice(0, n).sort((a, b) => d(b) - d(a));
}

/** A row's second line: the company, then what the rule's line says after its name ("NVIDIA · 8 d"); the rule's own line
 *  until the names have loaded. */
export const holdLine = (r: HoldingRowData, name: string | null) => (name ? [name, r.book ? r.sub?.split(" · ")[1] : r.sub].filter(Boolean).join(" · ") : r.sub);
