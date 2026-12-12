// #1324 (UI-06, audit 5 section 5.3): Positions on desktop and tablet as a table: weight, value, since bought, today,
// held, the nearest sell reading; a total row and a cash row; sorting; the weight of each sector. Pure: unit-tested in
// holdings.test.ts. Every figure comes from answers the page already has (kb_book, the marks); nothing new is fetched.
import type { Reading } from "./multiday";
import { sellWhen } from "./multiday";

/** kb_book's `sector` is the sector fund the rule's daily view uses (XLV …): its sector's name. */
const FUND: Record<string, string> = {
  XLB: "Materials", XLC: "Communication services", XLE: "Energy", XLF: "Financials", XLI: "Industrials", XLK: "Technology",
  XLP: "Consumer staples", XLRE: "Real estate", XLU: "Utilities", XLV: "Health care", XLY: "Consumer discretionary",
};
/** "Health care" for XLV; another text as it came; null when not known. */
export function sectorName(raw: unknown): string | null {
  if (typeof raw !== "string" || !raw.trim() || raw.trim().toLowerCase() === "unknown") return null;
  const s = raw.trim();
  return FUND[s.toUpperCase()] ?? s;
}

export interface HoldingRow {
  key: string; symbol: string; rule: string | null;
  value: number; weight: number | null;           // share of the pot, 0..1
  gain: number | null; gainPct: number | null;    // since bought
  day: number | null;                             // per cent today, when a live price is known
  days: number | null;                            // held, in sessions
  sector: string | null;
  sells: Reading | null;                          // the reading nearest its threshold
  sellWhenRaw?: unknown;
}

/** How near a reading is to selling, 0 = at the line, 1 = far: rank by places left, a move by its share of the limit,
 *  the trend by how far above its average (10% counts as far). Null when it can't be told. */
function margin(raw: Record<string, unknown>): number | null {
  const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  if (raw.code === "rank") { const at = n(raw.reading), cut = n(raw.threshold); return at !== null && cut ? Math.max(0, (cut - at) / cut) : null; }
  if (raw.code === "gap") { const at = n(raw.reading_pct), cut = n(raw.threshold_pct); return at !== null && cut ? Math.max(0, (cut - at) / cut) : null; }
  if (raw.code === "trend") { const at = n(raw.reading_pct); return at !== null ? Math.max(0, Math.min(1, at / 10)) : null; }
  return null;
}
/** The rule's sell reading nearest its line (a met one first); null without readings. */
export function nearestSell(raw: unknown): Reading | null {
  const list = sellWhen(raw);
  if (!list.length) return null;
  const met = list.find((r) => r.met);
  if (met) return met;
  const raws = (Array.isArray(raw) ? raw : []).filter((x): x is Record<string, unknown> => !!x && typeof x === "object");
  let best: Reading | null = null, bestM = Infinity;
  for (const r of list) {
    const m = margin(raws.find((x) => x.code === r.code) ?? {});
    if (m !== null && m < bestM) { best = r; bestM = m; }
  }
  return best ?? list[0];
}
/** The short form for a table cell, the line it sells at included:
 *  "rank 10 of 268 · out past 54", "move 5.6% in 90 d · out past 15%", "1.9% above its 100-day average · out below it". */
export function sellShort(r: Reading | null): string {
  if (!r) return "—";
  const rank = r.text.match(/^Ranked (\d+)(?: of (\d+))?: sells when outside the top (\d+)/);
  if (rank) return `rank ${rank[1]}${rank[2] ? ` of ${rank[2]}` : ""} · out past ${rank[3]}`;
  const gap = r.text.match(/^Largest daily move ([\d.]+%) in (\d+|recent) days: sells after one over ([\d.]+%)/);
  if (gap) return `move ${gap[1]} in ${gap[2] === "recent" ? "recent" : `${gap[2]} d`} · out past ${gap[3]}`;
  const trend = r.text.match(/^(.+ (?:above|below) its .+ average): sells when below it/);
  if (trend) return `${trend[1]} · out below it`;
  return r.text;
}

export type SortKey = "stock" | "weight" | "value" | "gain" | "day" | "days";
export type SortDir = "ascending" | "descending";
export function sortRows(rows: readonly HoldingRow[], key: SortKey, dir: SortDir): HoldingRow[] {
  const v = (r: HoldingRow): number | string | null => key === "stock" ? r.symbol : key === "weight" ? r.weight ?? r.value : key === "value" ? r.value
    : key === "gain" ? r.gainPct : key === "day" ? r.day : r.days;
  const s = dir === "ascending" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const x = v(a), y = v(b);
    if (x === null && y === null) return a.symbol.localeCompare(b.symbol);
    if (x === null) return 1;   // unknowns last, either way
    if (y === null) return -1;
    if (typeof x === "string" || typeof y === "string") return s * String(x).localeCompare(String(y));
    return s * (x - y) || a.symbol.localeCompare(b.symbol);
  });
}

export interface Totals { value: number; weight: number | null; gain: number | null; cash: number | null; cashWeight: number | null }
/** The total row (the same sum as the header's "invested") and the cash row (the pot less what is invested). */
export function totals(rows: readonly HoldingRow[], pot: number | null): Totals {
  const value = rows.reduce((a, r) => a + r.value, 0);
  const gains = rows.filter((r) => r.gain !== null);
  const cash = pot !== null ? pot - value : null;
  return { value, weight: pot ? value / pot : null, gain: gains.length ? gains.reduce((a, r) => a + (r.gain ?? 0), 0) : null,
    cash, cashWeight: pot && cash !== null ? cash / pot : null };
}

/** Each sector's share of the pot, largest first; holdings with no sector are "Not known". */
export function bySector(rows: readonly HoldingRow[], pot: number | null): { sector: string; weight: number; n: number }[] {
  if (!pot) return [];
  const m = new Map<string, { v: number; n: number }>();
  for (const r of rows) {
    const k = r.sector ?? "Not known", g = m.get(k) ?? { v: 0, n: 0 };
    m.set(k, { v: g.v + r.value, n: g.n + 1 });
  }
  return [...m].map(([sector, g]) => ({ sector, weight: g.v / pot, n: g.n })).sort((a, b) => b.weight - a.weight || a.sector.localeCompare(b.sector));
}

/** "5.9%" for a share 0..1; "—" when not known. */
export const weightText = (w: number | null) => (w === null ? "—" : `${(w * 100).toFixed(1)}%`);
