// An example of what a rule could hold, and stocks that go with a list: large companies first. Never today's real ranking.
import type { Settings } from "../custom/contract";
import { SECTOR_SYMBOLS, base, count, fromSettings, type ListRef } from "../custom/universe";
import { checksOn } from "./model";

// Large companies first, so the example shows logos everyone knows; the rest of the chosen stocks follow.
const KNOWN = "MSFT V COST LIN MA ADP WMT PG KO JPM HD TXN AVGO MCD SPGI HON ABBV CSCO TMUS BRK-B AAPL NVDA AMZN CAT GE XOM NEE LLY UNH JNJ".split(" ");
/** The top `pct` of `of` stocks as the engine cuts it: rounded up (strategies/momentum.on_event). */
export const topOf = (pct: unknown, of: number) => Math.ceil(((Number(pct) || 0) / 100) * of);
/** The most stocks one decision buys, and the most the book holds, from `of` stocks; counts.fixture.json has the engine's own
 *  answers. A stock is kept while it is in the top `exit_top_pct`; with checks the best that pass may stand below that, and a
 *  shortest time held keeps any stock for a while. */
export function most(eff: Settings, of: number): { pick: number; hold: number } {
  const names = Number(eff.max_names) || 0, fresh = typeof eff.new_names_max === "number" ? eff.new_names_max : Infinity;
  const kept = topOf(eff.exit_top_pct, of), below = eff.rule === "own_rule" && checksOn(eff) ? Math.min(fresh, topOf(eff.enter_top_pct, of - kept)) : 0;
  return { pick: Math.min(topOf(eff.enter_top_pct, of), names, fresh), hold: Math.min(names, eff.min_hold_days != null ? of : kept + below) };
}
/** The share of the pot of one stock: an equal place (risk/portfolio.place_share, 3% stay aside for costs), or the most it can be. */
function shareOf(eff: Settings): string {
  const n = (k: string, none: number) => (typeof eff[k] === "number" ? eff[k] as number : none), invest = Math.max(0, Math.min(n("max_exposure_pct", 60), 100 - n("min_cash_pct", 0), 97));
  const place = invest / Math.max(1, n("max_names", 1)), want = eff.size_by === "same" ? place : eff.size_by === "score" ? 1.5 * place : invest;
  const x = Math.min(want, n("max_name_pct", 100), n("max_sector_pct", 100));
  return `${eff.size_by === "same" ? "" : "up to "}${Math.round(x * 10) / 10}%`;
}
/** Stocks from the chosen ones: as many as one decision could buy, or (`hold`) as many as the rule could own. */
export function example(eff: Settings, lists: ListRef[], hold = false): { symbols: string[]; n: number; share: string } {
  const u = fromSettings(eff), out = new Set(u.exclude), pool = (base(u, lists) ?? []).filter((s) => !out.has(s)), inPool = new Set(pool);
  const n = most(eff, count(u, lists))[hold ? "hold" : "pick"], sorted = [...KNOWN.filter((s) => inPool.has(s)), ...pool.filter((s) => !KNOWN.includes(s))];
  return { symbols: sorted.slice(0, n), n, share: shareOf(eff) };
}
export const NOT_REAL = "Example, not today's real ranking.";
export const FIRST = 14; // on a phone
/** "What it would pick: up to 20 stocks". */
export const exampleHead = (title: string, n: number) => `${title}: up to ${n} stock${n === 1 ? "" : "s"}`;
export const exampleFoot = (n: number) => `${n > FIRST ? `First ${FIRST} of ${n}. ` : ""}${NOT_REAL}`;

/** Large companies from the sectors already in the list, so the next ones are a tap away. */
export function goesWith(have: string[]): string[] {
  const mine = Object.values(SECTOR_SYMBOLS).filter((xs) => xs.some((s) => have.includes(s))), known = "MSFT NVDA AAPL AMZN GOOGL AVGO V MA COST WMT KO PG MCD HD JPM LLY UNH JNJ CRM TXN CAT GE XOM NEE LIN".split(" ");
  const near = known.filter((s) => mine.some((xs) => xs.includes(s))), rest = known.filter((s) => !near.includes(s));
  return [...near, ...rest].filter((s) => !have.includes(s)).slice(0, 6);
}
