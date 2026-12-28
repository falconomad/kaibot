// #1325 (UI-07, audit 5 section 5.4): Activity lists one row per order, not one per fill. A weekly send of up to about
// 54 orders, many filled in parts, would otherwise be a wall of rows. Pure: unit-tested in orders.test.ts.
//
// - Fills are grouped by the order's client id (`coid`) when the row has one. Older multi-day rows have none: then by
//   rule, stock, side and the session day in New York (the rule sends one order per stock and side a day). A day
//   trade's fills are grouped by their trade and side. Anything else stays one fill, one order.
// - A multi-day sale carries no result on its fills (0050); the closed holding does (kb_book_closed, lib/multiday
//   parseSold): it is matched by rule, stock and the session the holding closed, a part of it by its order (saleResult).
// - A send day gets one summary: how many sold and bought, and whether every order of that day's plan filled.
import type { Book } from "./book";
import { type Plan, type Sold, saleResult } from "./multiday";
import { type Fill, fillTime } from "./tapesales";
import { shares } from "./fmt";

export interface Order {
  key: string; side: "buy" | "sell"; symbol: string; strategy: string; source: "multi_day" | "day";
  qty: number; avgPx: number; value: number; fills: Fill[];
  /** the last fill's time (broker time when sent), for sorting and the row's clock */
  ts: string; first: string;
  /** the session day in New York, YYYY-MM-DD */
  session: string;
  why: string | null; coid: string | null; tradeId: number | null;
  /** the result: a day trade's from its fills, a multi-day sale's from the closed holding; null when not known */
  pnl: number | null;
  /** R31-APP-2: after this sale shares of the stock are still held (sharesLeft), so it is not under Closed */ left?: boolean;
}

const nyDay = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
/** The session day of a time, in New York: YYYY-MM-DD. */
export const sessionOf = (iso: string) => nyDay.format(new Date(iso));

function keyOf(f: Fill): string {
  if (f.coid) return `coid:${f.coid}`;
  if (f.source === "multi_day") return `md:${f.strategy}:${f.symbol}:${f.side}:${sessionOf(fillTime(f).ts)}`;
  if (f.trade_id != null) return `trade:${f.trade_id}:${f.side}`;
  return `fill:${f.symbol}:${f.side}:${f.ts}:${f.qty}:${f.venue_px}`;
}

/** Fills grouped into orders, newest order first; the fills of an order oldest first. */
export function groupOrders(fills: readonly Fill[], sold: readonly Sold[] = []): Order[] {
  const by = new Map<string, Fill[]>();
  for (const f of fills) {
    const k = keyOf(f);
    const g = by.get(k);
    if (g) g.push(f); else by.set(k, [f]);
  }
  const out: Order[] = [];
  for (const [key, g] of by) {
    g.sort((a, b) => fillTime(a).ts.localeCompare(fillTime(b).ts));
    const f0 = g[0], last = g[g.length - 1];
    const qty = g.reduce((a, f) => a + f.qty, 0);
    const value = g.reduce((a, f) => a + f.qty * f.venue_px, 0);
    const ts = fillTime(last).ts, session = sessionOf(ts);
    const md = f0.source === "multi_day";
    let pnl: number | null = null;
    if (f0.side === "sell") {
      const known = g.filter((f) => f.pnl_usd != null);
      if (known.length) pnl = known.reduce((a, f) => a + (f.pnl_usd ?? 0), 0);
      else if (md) pnl = saleResult(sold, { symbol: f0.symbol, rule: f0.strategy, session, coid: f0.coid });
    }
    out.push({ key, side: f0.side, symbol: f0.symbol, strategy: f0.strategy, source: md ? "multi_day" : "day", qty, avgPx: qty ? value / qty : f0.venue_px,
      value, fills: g, ts, first: fillTime(f0).ts, session, why: g.find((f) => f.exit_reason)?.exit_reason ?? null, coid: f0.coid ?? null,
      tradeId: f0.trade_id ?? null, pnl });
  }
  return out.sort((a, b) => b.ts.localeCompare(a.ts));
}

/** Whether shares of the stock were left after this sale: what the newest book holds, less the sale when that book is from before it. */
export const sharesLeft = (o: Order, b: Book | null | undefined) =>
  (b?.positions.find((p) => p.rule === o.strategy && p.symbol === o.symbol)?.qty ?? 0) > (new Date(b?.now?.ts ?? b?.ts ?? 0) < new Date(o.ts) ? o.qty : 0);

/** "9 shares", "1 share" (lib/fmt `shares`, #1328). */
export const sharesText = shares;

/** `planned`: the day is the send day of the rule's plan (a fail-safe sale on another day is just "orders"). */
export interface DaySummary { sold: number; bought: number; planned: boolean; filled: "all" | "some" | null; notFilled: number; /** R11-APP-1: orders of which only some shares were filled */ part: number }

/** One day's orders in a line's worth of facts. `filled` is "all" only when that day's plan lists its orders and every
 *  one of them is filled; `notFilled` counts the orders the venue let expire that day (lib/engineevents), `part` those with some
 *  shares filled first. */
export function daySummary(orders: readonly Order[], plans: readonly Plan[], notFilled = 0, part = 0): DaySummary {
  const session = orders[0]?.session ?? null;
  const plan = session ? plans.find((p) => p.fillsAt === session && p.orders.length) : undefined;
  // R69-WEB-1: a sale beside the plan ("Sell everything", an end line) is no part of it: what else it was to sell is not known here
  const inPlan = (o: Order) => plan!.orders.some((q) => q.symbol === o.symbol && (q.action === "resize" ? (q.sharesTarget > q.sharesNow ? "buy" : "sell") : q.action) === o.side);
  const filled = notFilled + part > 0 ? "some" : plan ? (plan.orders.every((o) => o.state === "filled") && orders.every(inPlan) ? "all" : "some") : null;
  return { sold: orders.filter((o) => o.side === "sell").length, bought: orders.filter((o) => o.side === "buy").length,
    planned: !!plan, filled, notFilled, part };
}

/** "Planned orders · 2 sold, 0 bought · all filled" */
export function summaryText(s: DaySummary): string {
  const parts = [...(s.planned ? ["Planned orders"] : []), `${s.sold} sold, ${s.bought} bought`];
  if (s.part) parts.push(`${s.part} filled in part`);
  if (s.notFilled) parts.push(`${s.notFilled} not filled at the close`);
  else if (s.filled === "all") parts.push("all filled");
  return parts.join(" · ");
}
