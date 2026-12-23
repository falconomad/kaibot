// An example of what a rule could hold, and stocks that go with a list: large companies first. Never today's real ranking.
import type { Settings } from "../custom/contract";
import { SECTOR_SYMBOLS, base, count, fromSettings, type ListRef } from "../custom/universe";

// Large companies first, so the example shows logos everyone knows; the rest of the chosen stocks follow.
const KNOWN = "MSFT V COST LIN MA ADP WMT PG KO JPM HD TXN AVGO MCD SPGI HON ABBV CSCO TMUS BRK-B AAPL NVDA AMZN CAT GE XOM NEE LLY UNH JNJ".split(" ");
/** Stocks from the chosen ones, as many as the rule may hold, an even share each. */
export function example(eff: Settings, lists: ListRef[]): { symbols: string[]; n: number; share: string } {
  const u = fromSettings(eff), out = new Set(u.exclude), pool = (base(u, lists) ?? []).filter((s) => !out.has(s)), inPool = new Set(pool);
  const n = Math.min(Number(eff.max_names) || 0, count(u, lists)), sorted = [...KNOWN.filter((s) => inPool.has(s)), ...pool.filter((s) => !KNOWN.includes(s))];
  const each = n ? Math.min(Number(eff.max_exposure_pct ?? 60) / n, typeof eff.max_name_pct === "number" ? eff.max_name_pct : 100) : 0;
  return { symbols: sorted.slice(0, n), n, share: `${each >= 10 ? Math.round(each) : Math.round(each * 10) / 10}%` };
}
export const NOT_REAL = "Example, not today's real ranking.";
export const FIRST = 14; // on a phone
/** "What it would pick: 20 stocks". */
export const exampleHead = (title: string, n: number) => `${title}: ${n} stock${n === 1 ? "" : "s"}`;
export const exampleFoot = (n: number) => `${n > FIRST ? `First ${FIRST} of ${n}. ` : ""}${NOT_REAL}`;

/** Large companies from the sectors already in the list, so the next ones are a tap away. */
export function goesWith(have: string[]): string[] {
  const mine = Object.values(SECTOR_SYMBOLS).filter((xs) => xs.some((s) => have.includes(s))), known = "MSFT NVDA AAPL AMZN GOOGL AVGO V MA COST WMT KO PG MCD HD JPM LLY UNH JNJ CRM TXN CAT GE XOM NEE LIN".split(" ");
  const near = known.filter((s) => mine.some((xs) => xs.includes(s))), rest = known.filter((s) => !near.includes(s));
  return [...near, ...rest].filter((s) => !have.includes(s)).slice(0, 6);
}
