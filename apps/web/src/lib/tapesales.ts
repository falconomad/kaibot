// Third audit, W-7 (#884): Activity's "Buys & sells" lists every sale, with the broker's own fill time. Pure:
// unit-tested in tapesales.test.ts.
//
// Three gaps the audit found, and how this file closes each:
// 1. A sale the watchdog made while the engine was down is booked by the engine as a `watchdog_close_booked` event
//    (engine/live_daily.py _book_failsafe_closes), not as a `multi_day_fill`, so kb_tape (0050) did not list it.
//    Migration 0056 lists it as a fill (`exit_reason: "watchdog_close"`, `activity`: the broker's activity id). Until
//    0056 is applied, or for a sale older than the loaded part of the tape, the same event read through kb_health is
//    turned into the same row here (`healthSales`); one sale is shown once (`mergeSales`: by activity id, else by
//    symbol, shares, price and minute).
//    A fail-safe stop (the watchdog's or the database dead-man's `kbdm-` / `kbwd-` stop) that filled is adopted by the
//    engine and booked as a `multi_day_fill` under the stop's client id: it was listed, with the decision's reason or
//    none. It now says "fail-safe stop filled" (`failsafeCoid`), from the client id, with or without 0056.
// 2. The time shown was when the engine booked the fill (seconds to a minute after the broker filled it: 16:00:07 ET
//    for fills at 15:59:55). An engine that sends the broker's `transaction_time` (the payload's `ts`, with 0056's
//    `filled_at`) is shown that time; an older row keeps the booking time and its sheet says so (`fillTime`).
// 3. Orders not filled at the close and corporate-action rows came only from kb_health's newest 80 events, so they
//    left the page within days. 0056 serves them from kb_tape as `kind: "event"` items, paged with the rest; they are
//    merged with kb_health's copies here, once each (`eventsFrom`).
import type { TapeItem } from "./api";

export type Fill = Extract<TapeItem, { kind: "fill" }>;
export type TapeEvent = Extract<TapeItem, { kind: "event" }>;
type Ev = { type: string; ts: string; run_id?: number | null; payload: Record<string, unknown> };

const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const str = (v: unknown, max = 80) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);
const pos = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN;
  return Number.isFinite(n) && n > 0 ? n : null;
};
const when = (v: unknown): string | null => (typeof v === "string" && Number.isFinite(Date.parse(v)) ? v : null);
const ofRun = (e: Ev, runId: number) => e.run_id === null || e.run_id === undefined || e.run_id === runId;

/** The sale codes this file adds to lib/multiday.ts reasonText's words. */
export const WATCHDOG_CLOSE = "watchdog_close";
export const FAILSAFE_STOP = "failsafe_stop";

/** A client id of a stop the watchdog or the database dead-man placed while the engine was silent (engine/failsafe.py
 *  FAILSAFE_PREFIX `kbdm`; older `kbwd-`): its fill is a fail-safe sale, whatever the decision said for the stock. */
export const failsafeCoid = (coid: string | null | undefined) => typeof coid === "string" && /^kb(dm|wd)-/.test(coid);

/** The time of a fill to show and to sort by: the broker's own fill time when the row has it, else when the engine
 *  booked it. `broker`: which one it is. */
export function fillTime(it: Fill): { ts: string; broker: boolean } {
  const f = when(it.filled_at);
  return f ? { ts: f, broker: true } : { ts: it.ts, broker: false };
}

/** kb_health's `watchdog_close_booked` events of the run as fill rows (payload {symbol, qty, px, order_id, activity,
 *  sleeves {rule: shares}, and from 0056's engine ts, fees}). One row per sale: the broker filled one order. */
export function healthSales(events: Ev[] | undefined, runId: number): Fill[] {
  return (events ?? []).filter((e) => e.type === "watchdog_close_booked" && ofRun(e, runId)).flatMap((e): Fill[] => {
    const p = obj(e.payload) ?? {}, symbol = str(p.symbol, 12), qty = pos(p.qty), px = pos(p.px);
    if (!symbol || qty === null || px === null) return [];
    const sleeves = Object.entries(obj(p.sleeves) ?? {}).filter(([, q]) => pos(q) !== null).map(([k]) => k);
    return [{ kind: "fill", source: "multi_day", ts: e.ts, filled_at: when(p.ts), side: "sell", qty, venue_px: px, shadow_px: null,
      fees: typeof p.fees === "number" && Number.isFinite(p.fees) ? p.fees : null, tag: null, symbol,
      strategy: sleeves[0] ?? "", trade_id: null, exit_reason: WATCHDOG_CLOSE, pnl_usd: null, coid: null,
      activity: str(p.activity, 80) }];
  });
}

const minute = (iso: string) => Math.floor(Date.parse(iso) / 60_000);
const sameSale = (a: Fill, b: Fill) => (a.activity && b.activity ? a.activity === b.activity
  : a.side === b.side && a.symbol === b.symbol && Math.abs(a.qty - b.qty) < 1e-9 && Math.abs(a.venue_px - b.venue_px) < 1e-6
    && Math.abs(minute(fillTime(a).ts) - minute(fillTime(b).ts)) <= 1);

/** kb_health's fail-safe sales (`healthSales`) that the tape does not list: all of them before 0056; after it, none
 *  that the tape has. While older pages are not loaded, only those not older than the oldest loaded row, so a sale
 *  appears once it would be on screen and is never shown twice when the older page arrives. */
export function mergeSales(tape: TapeItem[], extra: Fill[], complete: boolean): Fill[] {
  const fills = tape.filter((x): x is Fill => x.kind === "fill");
  const oldest = tape.length ? tape[tape.length - 1].ts : null;
  return extra.filter((s) => !fills.some((f) => f.exit_reason === WATCHDOG_CLOSE && sameSale(f, s))
    && (complete || oldest === null || Date.parse(s.ts) >= Date.parse(oldest)));
}

/** kb_health's events with 0056's tape events added, each (type, ts, symbol) once. The tape's own come first. */
export function eventsFrom(tape: TapeItem[], health: Ev[] | undefined): Ev[] {
  const own: Ev[] = tape.filter((x): x is TapeEvent => x.kind === "event")
    .map((x) => ({ type: x.type, ts: x.ts, run_id: x.run_id ?? null, payload: obj(x.payload) ?? {} }));
  const key = (e: Ev) => `${e.type}|${Date.parse(e.ts)}|${str(obj(e.payload)?.symbol, 12) ?? ""}`;
  const seen = new Set(own.map(key));
  return [...own, ...(health ?? []).filter((e) => !seen.has(key(e)))];
}
