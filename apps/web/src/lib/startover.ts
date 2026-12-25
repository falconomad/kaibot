// #1319 (UI-01, audit 5 section 5.12): starting a new run while one is in progress sells every stock of that run and
// ends it. The engine does this by design (src/kaibot/engine/commands.py `_flat_for_command`: a `new_run` is
// completed only when the old book is flat, then `_new_run` ends the old run). This module says which run that is and
// what it holds, so the wizard can show it before anything can be pressed. Pure: unit-tested in startover.test.ts.
import type { Run } from "./api";
import type { Book } from "./book";
import { bookTotals } from "./book";
import { dateWord } from "./fmt";
import { addDays, isTradingDay, sendFromMin } from "./nyse";
import { NAME } from "../brand/brand";
import type { Replaces } from "./runname";

/** Statuses after which a run is over: nothing of it is sold by a new run. Every other status (scheduled, running,
 *  paused, halted, or one this page does not know) is treated as in progress, so the warning shows when in doubt. */
const OVER = new Set(["ended", "stopped"]);

/** The paper run a new run would end, or null. Replays are never ended by a new run. */
export function runInProgress(runs: readonly Run[] | undefined): Run | null {
  return (runs ?? []).find((r) => r.kind === "paper" && !OVER.has(r.status)) ?? null;
}

/** What a new main run says it replaces (migration 0111), from the list of runs on the screen: the run in progress, "none"
 *  when the list shows that there is none, null while that is not known (not loaded, or the last read failed). */
export function replacesOf(runs: readonly Run[] | undefined, failed: boolean): Replaces | null {
  return runInProgress(runs)?.id ?? (runs && !failed ? "none" : null);
}

export interface Holding { stocks: number; invested: number; pot: number | null }

/** What the run holds at its last close: the number of stocks, their value, and the pot (cash included). Null: not known,
 *  never "nothing" (#1971). kb_book has no session until the run's first close is booked, so a run that bought its first
 *  stocks an hour ago answers with an empty list; and money in stocks beside an empty list is a list that was not read. */
export function holding(b: Book): Holding | null {
  const stocks = b.positions.filter((p) => p.qty > 0).length;
  const invested = b.invested ?? bookTotals(b).invested;
  if (b.session === null || (stocks === 0 && invested > 0)) return null;
  return { stocks, invested, pot: b.sold?.pot ?? b.equityReported ?? b.equity };
}

/** #1971: the book is the last booked close, not now. True once the rule's send window (15:50 ET) of a later trading day
 *  has begun: from then until that day's close is booked, a count from the book may miss what was bought since. */
export function tradedSince(session: string | null | undefined, now: Date): boolean {
  if (!session) return false;
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(now).map((x) => [x.type, x.value]));
  const today = `${p.year}-${p.month}-${p.day}`, min = Number(p.hour) * 60 + Number(p.minute);
  for (let d = addDays(session, 1), i = 0; d <= today; d = addDays(d, 1), i++)
    if (i > 14 || (isTradingDay(d) && (d < today || min >= sendFromMin(d)))) return true;
  return false;
}

/** R5-APP-1: what was sold after the close that the book is of (lib/book.heldBook), in one sentence; null when nothing was. */
export function soldSince(b: Book | null | undefined, now = new Date()): string | null {
  if (!b?.sold) return null;
  const { symbols: s, ts } = b.sold, et = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(d), day = et(new Date(ts));
  const who = !b.positions.length ? "Every stock was" : s.length > 2 ? `${s.length} stocks were` : `${s.join(" and ")} ${s.length > 1 ? "were" : "was"}`;
  return day === et(now) ? `${who} sold today; the result is booked after the close.` : `${who} sold on ${dateWord(day)}; the result shows once that day's close is booked.`;
}

/** The heading and line in place of an empty list of holdings (Home, Portfolio). "None" is said only of a booked close,
 *  and as of that close; a book that loads, failed, or has no close yet is not "nothing held". `live`: the run goes on. */
export function noHoldings(b: Book | null | undefined, failed: boolean, live = true): { title: string; line: string } {
  if (!b) return { title: "Holdings", line: failed ? `${NAME} can't read the holdings right now.` : "Loading the holdings…" };
  if (b.session === null) return { title: "Holdings", line: `The stocks ${NAME} buys show here once this run's first close is booked.` };
  if (!holding(b)) return { title: "Holdings", line: `${NAME} can't read the holdings right now.` };
  if (b.sold) return { title: "No stocks now", line: soldSince(b)! };
  return { title: "No stocks at the last close", line: live ? "Stocks bought since then show here once the next close is booked." : "" };
}

/** "1 stock", "24 stocks". */
export const stocksWord = (n: number) => `${n} ${n === 1 ? "stock" : "stocks"}`;

/** The last button of the wizard: it names what happens. `since`: tradedSince, so the count may be too low. */
export function startLabel(h: Holding | null, inProgress: boolean, since = false): string {
  if (!inProgress) return "Start paper run";
  if (!h || h.stocks === 0) return "End this run and start the new one";
  if (since) return "Sell everything and start the new run";
  return `Sell ${stocksWord(h.stocks)} and start the new run`;
}

/** W6-2 (#1576): a `new_run` the engine has not picked up yet (kb_health's pending_commands), the oldest first, or
 *  null. While one waits the wizard does not queue a second: the engine would end the run the first one starts. */
export function pendingNewRun(pending: readonly { kind: string; ts: string }[] | undefined): { ts: string } | null {
  const mine = (pending ?? []).filter((p) => p.kind === "new_run");
  if (!mine.length) return null;
  return mine.reduce((a, b) => (Date.parse(b.ts) < Date.parse(a.ts) ? b : a));
}
