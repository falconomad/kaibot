// #1070: the extended-hours price on Home and Positions (rules and maths: lib/extended.ts). Its own muted line, apart
// from the pot and the booked rows: it never replaces a figure on screen and is never drawn on a chart.
import { type ExtView, NONE_TEXT, THIN_NOTE, potLineText } from "../lib/extended";

export { useExtended } from "../lib/useExtended";

/** Home: one line under the pot, e.g. "Overnight · 03:12 ET: pot ≈ $95,840.12 (+0.30% vs last close)", and the thin
 *  trading hint. Nothing at all when hidden. */
export function ExtendedPot({ v }: { v: ExtView }) {
  if (v.state === "hidden") return null;
  return (
    <div className="ext-pot muted" data-testid="ext-pot">
      {v.state === "none" ? <p className="ext-line">{NONE_TEXT}</p> : (
        <p className="ext-line num">{potLineText(v)}{v.traded < v.held ? <span> · {v.traded} of {v.held} stocks traded</span> : null}</p>
      )}
      <p className="ext-hint" title={THIN_NOTE}>Thin trading, estimate only{v.delayed ? " · 15 min delayed" : ""}. The pot stays at the last close.</p>
    </div>
  );
}
