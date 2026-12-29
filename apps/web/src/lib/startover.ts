// What a run holds, in words: the count for a question, what was traded since the last close, and what stands in place of an
// empty list (Home, Portfolio). In the first load; what only a start or a sale asks is lib/startrun.ts. Pure: startover.test.ts.
import type { Book } from "./book";
import { bookTotals } from "./book";
import { dateWord, etDay } from "./fmt";
import { addDays, isTradingDay } from "./nyse";
import { NAME } from "../brand/brand";

export interface Holding { stocks: number; invested: number; pot: number | null }

/** What the run holds at its last close, or now where the book is heldBook's: the number of stocks, their value, and the pot (cash included). Null: not known,
 *  never "nothing" (#1971). kb_book has no session until the run's first close is booked, so a run that bought its first
 *  stocks an hour ago answers with an empty list; and money in stocks beside an empty list is a list that was not read. */
export function holding(b: Book): Holding | null {
  const stocks = b.positions.filter((p) => p.qty > 0).length + (b.now?.bought.length ?? 0);
  const invested = b.invested ?? bookTotals(b).invested;
  if (b.session === null || (stocks === 0 && invested > 0)) return null;
  return { stocks, invested, pot: b.equityReported ?? b.equity };
}

/** R62-PHONE-2: new shares may also come from a spin-off or a merger, so no buy is claimed.
 *  R5-APP-1: what was sold and bought after the close that the book is of (lib/book.heldBook), in one line; null when nothing
 *  was. `closed`: under the closed holdings, where only what was sold belongs. */
export function soldSince(b: Book | null | undefined, now = new Date(), closed = false): string | null {
  const x = b?.now;
  if (!b || !x) return null;
  const day = etDay(new Date(x.ts));
  let next = addDays(b.session!, 1);
  while (!isTradingDay(next)) next = addDays(next, 1);
  // with a close between the two that was never booked, the row does not say on which day it was
  const today = day === etDay(now) && next === day, when = today ? "today" : next < day ? `since the close of ${dateWord(b.session!)}` : `on ${dateWord(day)}`;
  const shows = today ? "" : ` once ${next < day ? "the next" : "that day's"} close is booked`, held = b.positions.length + x.bought.length;
  const list = (s: string[], many = "were", one = "was") => (s.length > 1 ? `${s.slice(0, -1).join(", ")} and ${s.at(-1)} ${many}` : `${s[0]} ${one}`), got = x.bought.map((p) => p.symbol);
  return [x.sold.length && `${!held && !x.open ? "Every stock was" : x.sold.length > 2 ? `${x.sold.length} stocks were` : list(x.sold)} sold ${when}; the result ${today ? "is booked after the close" : `shows${shows}`}.`,
    !closed && got.length && `${list(got, "are", "is")} new ${when}; what is still held shows here${shows || " after the close"}.`,
    !closed && x.resized.length && `The number of shares of ${x.resized.join(", ")} changed ${when}.`,
    x.open && !closed && `Orders were still open at ${new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit" }).format(new Date(x.ts))} ET.`].filter(Boolean).join(" ") || null;
}

/** The heading and line in place of an empty list of holdings (Home, Portfolio). "None" is said only of a booked close,
 *  and as of that close; a book that loads, failed, or has no close yet is not "nothing held". `live`: the run goes on. */
export function noHoldings(b: Book | null | undefined, failed: boolean, live = true): { title: string; line: string } {
  if (!b) return { title: "Holdings", line: failed ? `${NAME} can't read the holdings right now.` : "Loading the holdings…" };
  if (b.session === null) return { title: "Holdings", line: `The stocks ${NAME} buys show here once this run's first close is booked.` };
  if (!holding(b)) return { title: "Holdings", line: `${NAME} can't read the holdings right now.` };
  if (b.now) { const n = b.now.bought.length; return { title: n ? `Holding ${n}` : b.now.open ? "Holdings" : "No stocks now", line: soldSince(b) ?? "" }; }
  return { title: "No stocks at the last close", line: live ? "Stocks bought since then show here once the next close is booked." : "" };
}
