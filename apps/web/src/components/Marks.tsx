// Live marks on the page (stakeholder, 19 Nov 2026: "why the amounts on the dashboard are not updating in realtime"):
// the poll of /api/marks, the stream, the quiet "Prices paused" marker, and a holding's change today. Stakeholder,
// 23 Nov 2026: no line counting seconds ("Live · prices 4 s ago", "Updated a minute ago"). #604: the prices' age is
// one input of the shared freshness cue (lib/freshness.ts bookFreshness, components/Fresh.tsx). The maths and the rules for when the prices may be used are in lib/marks.ts.
import { pct, tone } from "../lib/fmt";
import { Tick } from "./Tick";

export { useMarks } from "../lib/useMarks";

/** A holding's change today against the previous close, in percent: shown only while the prices are live. `waiting`
 *  keeps the line's place until the first prices arrive, so the rows do not grow under the reader's thumb. */
/** W6-5 (#1579): `note` says when the row's price is not live (lib/book.markNote: "as of 10:02 ET", "no trade yet
 *  today"); it shows even when there is no change today, so a frozen price never reads as live. */
export function DayChange({ pct: p, waiting = false, note = null }: { pct: number | null | undefined; waiting?: boolean; note?: string | null }) {
  if ((p === null || p === undefined) && note) return <span className="day mark-note">{note}</span>;
  if (p === null || p === undefined) return waiting ? <span className="day" aria-hidden="true">{" "}</span> : null;
  const r = Math.round(p * 100) / 100;
  return <span className="day"><Tick value={r} className={tone(r)}>{pct(r)}</Tick> today{note && <span className="mark-note"> · {note}</span>}</span>;
}
