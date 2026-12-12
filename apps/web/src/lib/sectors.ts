// #1331 (charts_v1 section 3): the book's weight per sector, against the level's sector cap. Pure: tested in
// sectors.test.ts. kb_book.positions[].sector is the sector fund's ticker the rule's daily view uses (XLV); people read
// a name ("Health care"), never the ticker.
import type { Book } from "./book";
import { sectorText } from "./multiday";

const NAMES: Record<string, string> = {
  XLV: "Health care", XLP: "Consumer staples", XLF: "Financials", XLI: "Industrials", XLY: "Consumer discretionary",
  XLE: "Energy", XLC: "Communication services", XLK: "Technology", XLU: "Utilities", XLB: "Materials", XLRE: "Real estate",
};
/** "XLV" -> "Health care"; a name the engine already sends stays as it is; unknown -> "Sector not known". */
export const sectorName = (raw: unknown) => { const s = sectorText(raw); return s ? NAMES[s.toUpperCase()] ?? s : "Sector not known"; };

export interface SectorRow { name: string; pct: number; value: number; stocks: number }
export interface Weights { sectors: SectorRow[]; cashPct: number | null; largest: { symbol: string; pct: number } | null; equity: number }

/** Each sector's share of the pot at the book's close (mark × shares / the pot), largest first. Null without a pot. */
export function sectorWeights(b: Pick<Book, "positions" | "equity" | "equityReported" | "cash">): Weights | null {
  const equity = b.equityReported ?? b.equity;
  if (!equity || equity <= 0) return null;
  const by = new Map<string, SectorRow>();
  let largest: Weights["largest"] = null;
  for (const p of b.positions) {
    const v = p.qty * p.mark, name = sectorName(p.sector);
    const r = by.get(name) ?? { name, pct: 0, value: 0, stocks: 0 };
    r.value += v; r.stocks += 1; r.pct = (r.value / equity) * 100;
    by.set(name, r);
    const pct = (v / equity) * 100;
    if (!largest || pct > largest.pct) largest = { symbol: p.symbol, pct };
  }
  return { sectors: [...by.values()].sort((a, c) => c.pct - a.pct), cashPct: b.cash !== null ? (b.cash / equity) * 100 : null, largest, equity };
}

/** "near the cap" from 90% of it (36% of a 40% cap). */
export const nearCap = (pct: number, cap: number) => pct >= 0.9 * cap;
