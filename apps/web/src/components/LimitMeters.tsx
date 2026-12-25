import { Meter, type RunCtx } from "./Shell";

/** W4-02 (#1185): the limit meter (Home, More): the run's end. For the multi-day book the
 *  run's end is the engine's book line ("Below peak / end line"), not the level's intraday run drawdown. */
export function LimitMeters({ meters }: { meters: NonNullable<RunCtx["meters"]> }) {
  const l = meters.limits;
  if (!l) return null;
  // #1370 (content guide 2.4 and 3): no daily stop applies to the rule that trades, so its meter is gone; a value against
  // its limit is words, not a slash ("3.2% below peak (ends at 27%)")
  return <Meter label="Below peak" value={`${l.dd.toFixed(1)}% below peak${l.runDd < 100 ? ` (ends at ${Number(l.runDd.toFixed(1))}%)` : ""}`} frac={l.dd / l.runDd} />;
}
