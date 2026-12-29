// Orders not filled at the close: the engine's event `multi_day_unfilled` (its fields: lib/engineevents.ts). Apart from that file, which the
// first screen loads: only Activity and Portfolio say these.
import { DATE, type Ev, num, ofRun, str } from "./engineevents";
import { NAME } from "../brand/brand";

export interface Unfilled { ts: string; rule: string; symbol: string; side: "buy" | "sell"; qty: number; filled: number; left: number; session: string | null;
  /** the sale of a part of a holding (half or a third, at a stop or a gain): it is not sent again (docs/prereg/addenda/sell_parts_limits.md) */ part?: boolean }

/** The run's `multi_day_unfilled` events, newest first. */
export function unfilledFrom(events: Ev[] | undefined, runId: number): Unfilled[] {
  return (events ?? []).filter((e) => e.type === "multi_day_unfilled" && ofRun(e, runId)).flatMap((e): Unfilled[] => {
    const p = e.payload ?? {}, rule = str(p.strategy), symbol = str(p.symbol, 12), qty = num(p.qty), left = num(p.left);
    const side: Unfilled["side"] | null = p.side === "sell" ? "sell" : p.side === "buy" ? "buy" : null;
    if (!rule || !symbol || !side || qty === null || left === null || left <= 0) return [];
    const session = str(p.session, 10);
    return [{ ts: e.ts, rule, symbol, side, qty, filled: num(p.filled) ?? Math.max(0, qty - left), left,
      session: session && DATE.test(session) ? session : null, ...(/^(half|third)_/.test(str(p.purpose) ?? "") ? { part: true } : {}) }];
  }).sort((a, b) => b.ts.localeCompare(a.ts));
}

const shares = (n: number) => `${Number.isInteger(n) ? n : Number(n.toFixed(4))} share${n === 1 ? "" : "s"}`;
/** "MPC · 4 shares not filled · expired at the close" */
export const unfilledText = (u: Unfilled) => `${u.symbol} · ${shares(u.left)} not filled · expired at the close`;
/** The line under the symbol where the row already names it. */
export const unfilledLine = (u: Unfilled) => `${shares(u.left)} not filled · expired at the close`;
/** What happens next, from engine/live_daily.py's module notes. */
export const unfilledNext = (u: Unfilled) => u.side === "buy"
  ? `${NAME} tries the buy again at the next closes, until the rule's next decision.` // #366
  : u.part ? u.filled ? "This sale of a part is not sent again: the rest stays in the holding." : `${NAME} judges the stock again after the close.` // R52-PHONE-2
  : "The sale is sent again at the next session's close.";
export const unfilledDetail = (u: Unfilled) =>
  `${u.side === "buy" ? "Buy" : "Sale"} of ${shares(u.qty)}: ${u.filled ? `${shares(u.filled)} filled, ` : "none filled, "}${shares(u.left)} expired at the close.`;
