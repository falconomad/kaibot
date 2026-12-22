// #1319 (UI-01, audit 5 section 5.12): starting a new run while one is in progress sells every stock of that run and
// ends it. The engine does this by design (src/kaibot/engine/commands.py `_flat_for_command`: a `new_run` is
// completed only when the old book is flat, then `_new_run` ends the old run). This module says which run that is and
// what it holds, so the wizard can show it before anything can be pressed. Pure: unit-tested in startover.test.ts.
import type { Run } from "./api";
import type { Book } from "./book";
import { bookTotals } from "./book";

/** Statuses after which a run is over: nothing of it is sold by a new run. Every other status (scheduled, running,
 *  paused, halted, or one this page does not know) is treated as in progress, so the warning shows when in doubt. */
const OVER = new Set(["ended", "stopped"]);

/** The paper run a new run would end, or null. Replays are never ended by a new run. */
export function runInProgress(runs: readonly Run[] | undefined): Run | null {
  return (runs ?? []).find((r) => r.kind === "paper" && !OVER.has(r.status)) ?? null;
}

export interface Holding { stocks: number; invested: number; pot: number | null }

/** What the run holds at its last close: the number of stocks, their value, and the pot (cash included). Null: not known,
 *  never "nothing" (#1971). kb_book has no session until the run's first close is booked, so a run that bought its first
 *  stocks an hour ago answers with an empty list; and money in stocks beside an empty list is a list that was not read. */
export function holding(b: Book): Holding | null {
  const stocks = b.positions.filter((p) => p.qty > 0).length;
  const invested = b.invested ?? bookTotals(b).invested;
  if (b.session === null || (stocks === 0 && invested > 0)) return null;
  return { stocks, invested, pot: b.equityReported ?? b.equity };
}

/** "1 stock", "24 stocks". */
export const stocksWord = (n: number) => `${n} ${n === 1 ? "stock" : "stocks"}`;

/** The last button of the wizard: it names what happens. */
export function startLabel(h: Holding | null, inProgress: boolean): string {
  if (!inProgress) return "Start paper run";
  if (!h || h.stocks === 0) return "End this run and start the new one";
  return `Sell ${stocksWord(h.stocks)} and start the new run`;
}

/** W6-2 (#1576): a `new_run` the engine has not picked up yet (kb_health's pending_commands), the oldest first, or
 *  null. While one waits the wizard does not queue a second: the engine would end the run the first one starts. */
export function pendingNewRun(pending: readonly { kind: string; ts: string }[] | undefined): { ts: string } | null {
  const mine = (pending ?? []).filter((p) => p.kind === "new_run");
  if (!mine.length) return null;
  return mine.reduce((a, b) => (Date.parse(b.ts) < Date.parse(a.ts) ? b : a));
}
