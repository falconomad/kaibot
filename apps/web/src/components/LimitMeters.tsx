import { Meter, type RunCtx } from "./Shell";
import { pct } from "../lib/fmt";

/** W4-02 (#1185): the two limit meters (Home, More). For the multi-day book: the engine's book line only ("Book vs end
 *  line"), no day stop; otherwise the level's day-rule meters as before. */
export function LimitMeters({ meters }: { meters: NonNullable<RunCtx["meters"]> }) {
  const l = meters.limits;
  if (!l) return null;
  return (<>
    {l.dayStop !== null && <Meter label={meters.replay ? "Last day vs stop" : "Day vs stop"} value={`${pct(meters.dayPct)} / −${l.dayStop.toFixed(2)}%`}
      frac={meters.dayPct < 0 ? -meters.dayPct / l.dayStop : 0} />}
    <Meter label={l.book ? "Below peak / end line" : "Run drawdown"} value={`${l.dd.toFixed(1)} / ${l.runDd.toFixed(1)}%`} frac={l.dd / l.runDd} />
  </>);
}
