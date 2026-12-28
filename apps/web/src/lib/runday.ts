// The change beside the main run in "Your paper runs", for both apps: the pot's own, as Home shows it, with the day it is
// of. Audit 8, W8-5: kb_overview's `today.pnl` is the sum of the retired day rule's trades, so it read "$0.00 today".
import type { Overview, Run } from "./api";
import type { Book, SeriesPoint } from "./book";
import { type Marks, potLive } from "./marks";

export interface RunDay { usd: number; /** "today", "on Mon 21 Dec", or "since Fri 18 Dec" */ label: string }
/** Null while the overview or the book has not been read, and for a run without a figure of its own yet. */
export function runDay(run: Run, o: Overview | undefined, book: Book | null | undefined, series?: SeriesPoint[] | null, marks?: Marks | null, now = new Date()): RunDay | null {
  if (run.kind !== "paper" || !o || book === undefined) return null;
  const p = potLive(run, o, book, series, marks, now);
  return p.dayPnl === null || (p.source === "realised" && !p.fresh) ? null : { usd: p.dayPnl, label: p.dayLabel };
}
