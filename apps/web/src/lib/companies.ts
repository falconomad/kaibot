// Company names (symbols.json, scripts/sp500_names.py). Only the lazy pages show them (Positions, Position detail, Stock
// lists, the retired Strategy pages, Report), so the whole file stays out of the first load; a logo tile reads only its
// cut (data/logodata.ts). Lane sizeroom, 14 Dec 2026.
import meta from "../data/symbols.json";
import type { SymbolMeta } from "../data/logodata";

const META = meta as Record<string, SymbolMeta>;

/** The company's name, else the ticker itself. */
export const companyName = (s: string) => META[s]?.name ?? s;

export interface CompanyHit { symbol: string; name: string }
const ENDINGS = /[,.]?\s+(inc|incorporated|corp|corporation|co|company|plc|ltd|limited|holdings?|group|the)\.?$/i;
/** B7-10 / C7-8 (#1627, #1616): companies whose ticker or name matches what the owner typed, best first: the exact
 *  ticker, tickers that start with it, names whose words start with it, then names that contain it. Case and the
 *  usual endings (Inc., Corp.) are ignored. Only the S&P 500 names that ship with the app; anything else still goes to
 *  the ticker check as typed. */
export function searchCompanies(q: string, limit = 6): CompanyHit[] {
  const t = q.trim().replace(/^\$/, "").toLowerCase();
  if (!t) return [];
  const scored: { hit: CompanyHit; s: number }[] = [];
  for (const [symbol, m] of Object.entries(META)) {
    const name = (m?.name ?? "").replace(ENDINGS, "").replace(ENDINGS, "");
    const sym = symbol.toLowerCase(), nm = name.toLowerCase();
    const s = sym === t ? 0 : sym.startsWith(t) ? 1 : nm.startsWith(t) ? 2 : nm.split(/[\s&.,-]+/).some((w) => w.startsWith(t)) ? 3
      : t.length >= 3 && nm.includes(t) ? 4 : -1;
    if (s >= 0) scored.push({ hit: { symbol, name: m?.name ?? symbol }, s });
  }
  return scored.sort((a, b) => a.s - b.s || a.hit.symbol.length - b.hit.symbol.length || a.hit.symbol.localeCompare(b.hit.symbol))
    .slice(0, limit).map((x) => x.hit);
}
