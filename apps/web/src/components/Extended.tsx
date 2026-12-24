// #1070: the extended-hours price on Home and Positions (rules and maths: lib/extended.ts). Its own muted line, apart
// from the pot and the booked rows: it never replaces a figure on screen and is never drawn on a chart.
import { EXT_GHOST, type ExtView, THIN_NOTE, extLines } from "../lib/extended";

export { useExtended } from "../lib/useExtended";

/** One grey bar per line the words take at this width: more than fit are cut off (app.css .sk-lines). */
export const BARS = <span className="sk-lines">{[0, 1, 2, 3].map((i) => <i key={i} className="sk" />)}</span>;

/** Home and Portfolio: one line under the pot, e.g. "Overnight · 03:12 ET: pot ≈ $95,840.12 (+0.30% vs last close)", and the
 *  thin trading hint. Nothing at all when hidden. While the first answer is on its way (`waiting`: the page knows it too)
 *  two grey lines stand in their place, as tall as the longest answer at this width (app.css .ext-pot): the prices come
 *  about a second after the page and pushed all of it down (owner's recording, 24 Dec 2026). */
export function ExtendedPot({ v, waiting = false }: { v: ExtView; waiting?: boolean }) {
  const wait = v.state === "hidden" ? !!v.waiting : waiting;
  if (v.state === "hidden" && !wait) return null;
  const [line, hint] = v.state === "hidden" || wait ? [] : extLines(v);
  return (
    <div className={`ext-pot muted${wait ? " wait" : ""}`} data-testid="ext-pot" aria-hidden={wait || undefined}>
      <p className="ext-line num" data-ghost={EXT_GHOST[0]}>{line ? <span>{line}</span> : BARS}</p>
      <p className="ext-hint" data-ghost={EXT_GHOST[1]} title={THIN_NOTE}>{hint ? <span>{hint}</span> : BARS}</p>
    </div>
  );
}
