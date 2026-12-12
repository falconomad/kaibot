import { Meter, type RunCtx } from "./Shell";
import { pct } from "../lib/fmt";

/** W4-02 (#1185): the two limit meters (Home, More): the daily stop, and the run's end. For the multi-day book the
 *  run's end is the engine's book line ("Below peak / end line"), not the level's intraday run drawdown. */
export function LimitMeters({ meters }: { meters: NonNullable<RunCtx["meters"]> }) {
  const l = meters.limits;
  if (!l) return null;
  return (<>
    {l.dayStop !== null && <Meter label={meters.replay ? "Last day vs stop" : "Day vs stop"} value={`${pct(meters.dayPct)} / −${l.dayStop.toFixed(2)}%`}
      frac={meters.dayPct < 0 ? -meters.dayPct / l.dayStop : 0} />}
    <Meter label={l.book ? "Below peak / end line" : "Run drawdown"} value={`${l.dd.toFixed(1)} / ${l.runDd.toFixed(1)}%`} frac={l.dd / l.runDd} />
  </>);
}
