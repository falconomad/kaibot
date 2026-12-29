// #229 follow-ups on the data of PR #247 (migration 0020 and the engine's heartbeat). Every field is optional and read
// defensively: before 0020 is applied the new RPCs do not exist (they return null here, quietly), and before the engine
// code runs the new fields are absent. Shapes, from #247:
// - heartbeat detail.multi_day.book_line: { run_id, equity, peak, peak_ts, drawdown_pct, end_pct, ended }
// - kb_book.positions[].sell_when: [{ code: "rank", reading, threshold, of, met, as_of },
//     { code: "trend" | "gap", reading_pct, threshold_pct, window_days, met, as_of }]; .sector: text or null
// - kb_multiday_plan(p_run): { rules: [{ rule, decided_after_close_of, decided_at, fills_at_close_of, decides,
//     sell: [{symbol, why}], buy_candidates, orders: [{ symbol, shares_now, shares_target, action, why, coid, state }],
//     skipped, note }] }   state: planned | working | filled | canceled | refused | deferred
// - kb_book_closed(p_run, p_limit): [{ rule, symbol, opened_session, closed_session, qty, avg_cost, exit_px, pnl_usd,
//     dividends, days_held, reason }]
import { NAME } from "../brand/brand";
import type { BookLine } from "./bookline";
import { dateWord, day, shares } from "./fmt";
import { NO_END } from "./rule";
export * from "./bookline";
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const num = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN;
  return Number.isFinite(n) ? n : null;
};
const str = (v: unknown, max = 40) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);
const arr = (v: unknown, max = 200) => (Array.isArray(v) ? v.slice(0, max) : []);

// ---------------------------------------------------------------- 1. the stop line
const pctText = (v: number) => `${Number(v.toFixed(1))}%`;
/** #1333 d (content guide, "below peak"): "The pot is 2.2% below its peak. kaibo ends this rule if it falls 21% below
 *  its peak." (#229 item 1; was "Multi-day book: 2.2% below its peak · retires at 21%"). */
export function lineText(l: BookLine): string {
  if (l.ended) return `The pot fell ${pctText(l.endPct)} below its peak: ${NAME} ended this rule.`;
  return `${l.drawdownPct < 0.05 ? "The pot is at its peak." : `The pot is ${pctText(l.drawdownPct)} below its peak.`} ${l.endPct >= 100 ? NO_END : `${NAME} ends this rule if it falls ${pctText(l.endPct)} below its peak.`}`;
}

// ---------------------------------------------------------------- 3. sells when
export interface Reading { code: string; met: boolean; text: string; /** the session of the decision it was read at (`as_of`) */ asOf?: string | null }
export function sellWhen(raw: unknown): Reading[] {
  return arr(raw, 10).flatMap((r) => {
    const o = obj(r), code = str(o?.code, 20);
    if (!o || !code) return [];
    const met = o.met === true;
    const asOf = str(o.as_of, 10);
    return one(code, met, o).map((x) => ({ ...x, asOf }));
  });
}
function one(code: string, met: boolean, o: Record<string, unknown>): Reading[] {
  if (code === "rank") {
    const at = num(o.reading), cut = num(o.threshold), of = num(o.of);
    if (cut === null) return [];
    const least = num(o.min_hold); // R54-WEB-1: out of the top, and kept by the rule's shortest time held (the engine since 28 Dec)
    if (least !== null) return [{ code, met, text: `${at === null ? "Not ranked today" : `Ranked ${at}${of ? ` of ${of}` : ""}`}, outside the top ${cut}: kept until held ${least} trading days` }];
    return [{ code, met, text: at === null ? `Not ranked today: sells when outside the top ${cut}`
      : `Ranked ${at}${of ? ` of ${of}` : ""}: sells when outside the top ${cut}` }];
  }
  const at = num(o.reading_pct), cut = num(o.threshold_pct), days = num(o.window_days);
  if (code === "trend") return [{ code, met, text: at === null ? `Sells when below its ${days ?? ""}-day average`.replace("  ", " ")
    : `${at >= 0 ? `${pctText(at)} above` : `${pctText(-at)} below`} its ${days ?? "recent"}-day average: sells when below it` }];
  if (code === "gap" && cut !== null) return [{ code, met, text: at === null ? `Sells after a daily move over ${pctText(cut)}`
    : `Largest daily move ${pctText(at)} in ${days ?? "recent"} days: sells after one over ${pctText(cut)}` }];
  return [];
}
/** W4-08 (#1223): the readings are those of one decision, not of now. "as of the decision after the close of Tue 8 Dec"
 *  from the readings' own `as_of` (the newest when they differ); null when the engine did not send it. */
/** "Tue 8 Dec" for a session date (the date as written, not moved by a time zone): the app's one date style (S7-11). */
export const sessionDay = (s: string) => dateWord(s.slice(0, 10));
export function readingsAsOf(rs: readonly Reading[], day: (s: string) => string = sessionDay): string | null {
  const at = rs.map((r) => r.asOf).filter((x): x is string => !!x).sort().at(-1);
  return at ? `as of the decision after the close of ${day(at)}` : null;
}
/** The sector the rule's daily view uses; "unknown" and empty read as not known. */
export const sectorText = (raw: unknown) => { const s = str(raw, 40); return s && s.toLowerCase() !== "unknown" ? s : null; };

// ---------------------------------------------------------------- 2. the next close's plan
export type OrderState = "planned" | "working" | "filled" | "canceled" | "refused" | "deferred" | /** R11-APP-1: some of its shares, not all */ "part";
const STATES: OrderState[] = ["planned", "working", "filled", "canceled", "refused", "deferred"];
export interface PlanOrder { symbol: string; action: "buy" | "sell" | "resize"; sharesNow: number; sharesTarget: number; why: string | null; state: OrderState; /** why it was not sent, in the engine's words (from 0124; lib/planwords.ts) */ held?: string; /** the shares of it that were filled on its own day, when `state` is "part" */ got?: number }
export interface Plan { rule: string; decidedAfter: string | null; fillsAt: string | null; orders: PlanOrder[]; sellSoon: string[]; /** the names it may buy, best first */ buySoon?: string[]; /** the sizes were worked out: `orders` is all there is */ sized?: boolean; /** why no buy of it goes out as things stand (R23-APP-1, lib/planwords.ts withStop) */ stop?: BuyStop; /** false: the rule gave no list */ decides?: boolean; note: string | null;
  /** when the decision was taken (kb_multiday_plan `decided_at`, the engine's clock); read by lib/planlate.ts */ decidedAt?: string | null;
  /** from 0126: the rule's own limit that held its buys, and the stocks of which one share is too dear (lib/planwords.ts leftOut) */ paused?: PauseLimit; unaffordable?: string[];
  /** from 0127: the stocks whose buy the rule's "orders at most" limit left out (the plan event's `over_orders_max`, Monday's engine) */ overOrders?: string[];
  /** from 0133: the buys a limit left no room for; before the plan is sized, what is known in the evening (lib/planwords.ts limitText) */ limits?: Limit[];
  /** R10-APP-1: the latest day its buys were tried, its own or a later one, what was sent then (stock -> the order's state), what
   *  was held back and why, and what was bought since its own day. From 0124; an older database sends none */ last?: LastTry }
export type BuyStop = "sale" | "new_run" | "ended" | "paused";
/** `why`: 0133 kaibot.limit_kind, or from 0137 "weak": the market is weak, so the decision names no buy (`symbols` is empty), or from 0139 "rule": the rule buys nothing for a reason of its own (`text`: its limit's pause, or all places are taken); `add`: a stock it holds and would have bought more of */ export interface Limit { why: string; symbols: string[]; text?: string; pct?: number; max?: number; add?: boolean; /** before the orders, in a week that adjusts sizes: the trims can make room for it */ resize?: boolean }
export type PauseLimit = "week_loss" | "month_loss" | "losing_sales";
export interface LastTry { session: string | null; sent: Record<string, unknown>; held: Record<string, unknown>; bought: Record<string, unknown> }
export function parsePlan(raw: unknown): Plan[] {
  return arr(obj(raw)?.rules, 20).flatMap((r) => {
    const o = obj(r), rule = str(o?.rule, 80);
    if (!o || !rule) return [];
    // R66-WEB-1: taken after its own order day (late prices, the Mac off): that day's plan is not this decision's
    const fills = str(o.fills_at_close_of, 10), late = !!fills && (str(o.decided_at, 40) ?? "").slice(0, 10) > fills;
    const orders = (late ? [] : arr(o.orders)).flatMap((x) => {
      const q = obj(x), symbol = str(q?.symbol, 12), now = num(q?.shares_now), target = num(q?.shares_target);
      const action = ["buy", "sell", "resize"].includes(String(q?.action)) ? q!.action as PlanOrder["action"] : null;
      const state = STATES.find((s) => s === q?.state) ?? "planned", held = str(q?.held, 160);
      return q && symbol && now !== null && target !== null && action ? [inPart({ symbol, action, sharesNow: now, sharesTarget: target, why: str(q.why, 40), state, ...(held ? { held } : {}) }, num(q.filled_qty))] : [];
    });
    const buySoon = arr(o.buy_candidates, 100).flatMap((s) => str(s, 12) ?? []), note = str(o.note, 200);
    const l = obj(o.last);
    const sellSoon = arr(o.sell, 100).flatMap((s) => { const sym = str(obj(s)?.symbol, 12); return sym ? [sym] : []; });
    // without a plan of the send day the note says so (kb_multiday_plan)
    const sized = !late && (!!orders.length || !(sellSoon.length || note?.startsWith("sized at 09:00") || note === "no decision")); // R65-WEB-1: the empty plan of the day the decision was late
    const paused = (["week_loss", "month_loss", "losing_sales"] as const).find((x) => x === o.paused), unaffordable = arr(o.unaffordable, 100).flatMap((x) => str(x, 12) ?? []), overOrders = arr(o.over_orders_max, 100).flatMap((x) => str(x, 12) ?? []);
    const limits = arr(o.limits, 20).flatMap((x): Limit[] => { const l = obj(x), why = str(l?.why, 20), symbols = arr(l?.symbols, 100).flatMap((s) => str(s, 12) ?? []), pct = num(l?.pct), max = num(l?.max);
      const text = why === "rule" ? str(l?.text, 120) : null;
      return why && (symbols.length || why === "weak" || text) ? [{ why, symbols, ...(text ? { text } : {}), ...(max !== null ? { max, ...(pct !== null ? { pct } : {}) } : {}), ...(l!.add === true ? { add: true } : {}), ...(l!.resize === true ? { resize: true } : {}) }] : []; });
    return [{ rule, decidedAfter: str(o.decided_after_close_of, 10), fillsAt: str(o.fills_at_close_of, 10), orders, sellSoon, buySoon, sized, decides: o.decides !== false, note: sized ? note : null,
      decidedAt: str(o.decided_at, 40), ...(paused ? { paused } : {}), ...(unaffordable.length ? { unaffordable } : {}), ...(overOrders.length ? { overOrders } : {}), ...(limits.length ? { limits } : {}), ...(l ? { last: { session: str(l.session, 10), sent: obj(l.sent) ?? {}, held: obj(l.held) ?? {}, bought: obj(l.bought) ?? {} } } : {}) }];
  });
}
/** The database says "filled" from the first share on (R11-APP-1). `got`: the shares filled that day; null: not known. */
const inPart = (o: PlanOrder, got: number | null): PlanOrder => (o.state === "filled" && got !== null && got < Math.abs(o.sharesTarget - o.sharesNow) - 1e-6 ? { ...o, state: "part", got } : o);
/** The same from the orders that expired at the close: a database before 0124 does not say how many shares were filled. */
export const withExpired = (plans: Plan[], unfilled: readonly { rule: string; symbol: string; side: "buy" | "sell"; session: string | null; filled: number }[]): Plan[] => plans.map((p) => ({ ...p,
  orders: p.orders.map((o) => inPart(o, unfilled.find((u) => u.rule === p.rule && u.symbol === o.symbol && u.session === p.fillsAt && (u.side === "buy") === o.sharesTarget > o.sharesNow)?.filled ?? null)) }));
/** "2 of 5 bought" */
export const partText = (got: number, of: number, buy: boolean) => `${got} of ${of} ${buy ? "bought" : "sold"}`;
const OPEN: OrderState[] = ["planned", "working", "deferred"];
/** The tag on a held row: "Selling tonight", "Selling 3 tonight", "Adding 2 tonight"; the day instead of "tonight" when
 *  the orders do not go out today (`today`: New York's date); null when nothing is planned. */
export function rowTag(plans: Plan[], rule: string, symbol: string, today: string): string | null {
  const p = plans.find((x) => x.rule === rule);
  const at = !p?.fillsAt || p.fillsAt === today ? "tonight" : `on ${day(p.fillsAt)}`;
  const o = p?.orders.find((x) => x.symbol === symbol && OPEN.includes(x.state) && !x.held);
  if (o) {
    const d = o.sharesTarget - o.sharesNow;
    if (o.sharesTarget === 0) return `Selling ${at}`;
    return d > 0 ? `Adding ${d} ${at}` : `Selling ${-d} ${at}`;
  }
  return p && !p.orders.length && p.sellSoon.includes(symbol) ? `Selling ${at}` : null;
}
export const STATE_TEXT: Record<OrderState, string> = { planned: "planned", working: "waiting for the close", filled: "filled", canceled: "canceled",
  refused: "refused by the broker", deferred: "waits for a sale first", part: "filled in part" };

// ---------------------------------------------------------------- 4. sold
export interface Sold { rule: string; symbol: string; opened: string | null; closed: string; qty: number; avgCost: number; exitPx: number | null;
  /** the sale's result with the dividends booked while it was held, as a held stock's (R3-APP-1) */ pnl: number | null; dividends?: number; days: number | null; reason: string | null;
  /** R7-APP-2: each sale's own result, the holding's dividends shared by the shares sold (kb_book_closed `sales`, 0122).
   *  Absent from a database before 0122, and when the sales booked are not all of its shares */ parts?: Part[] }
interface Part { coid: string | null; session: string; qty: number; pnl: number }
const cents = (v: number) => Math.round(v * 100) / 100;
/** Together the parts are the row's own result to the cent: the last one has what rounding left. */
function parts(raw: unknown, qty: number, pnl: number, dividends: number): Part[] | undefined {
  const ps = arr(raw).flatMap((r): Part[] => {
    const o = obj(r), session = str(o?.session, 10), n = num(o?.qty), usd = num(o?.pnl_usd);
    return session && n && usd !== null ? [{ coid: str(o?.coid, 80), session, qty: n, pnl: usd }] : [];
  });
  if (!ps.length || Math.abs(ps.reduce((a, p) => a + p.qty, 0) - qty) > 1e-6) return undefined;
  let left = pnl;
  return ps.map((p, i) => { const v = i < ps.length - 1 ? cents(p.pnl + dividends * p.qty / qty) : cents(left); left -= v; return { ...p, pnl: v }; });
}
/** One sale's result, the same on Activity and on Results: its own part of the holding, by the order's id, else by its day;
 *  before 0122 the row's, on the day it closed. Null when no closed holding says it.
 *  R28-APP-1: Activity names a sale as the stock was called that day, a closed holding has the name of now: the order's id tells. */
export function saleResult(sold: readonly Sold[], o: { symbol: string; rule?: string; session: string; coid?: string | null }): number | null {
  const own = sold.filter((s) => (s.symbol === o.symbol || !!o.coid && !!s.parts?.some((p) => p.coid === o.coid)) && (o.rule === undefined || s.rule === o.rule) && s.pnl !== null), split = own.flatMap((s) => s.parts ?? []);
  const mine = split.filter((p) => o.coid && p.coid === o.coid), use = mine.length ? mine : split.filter((p) => p.session === o.session && !(o.coid && p.coid));
  return use.length ? cents(use.reduce((a, p) => a + p.pnl, 0)) : own.find((s) => !s.parts && s.closed === o.session)?.pnl ?? null;
}
/** `max`: at most this many rows are read (W6-24: the Closed list's "Show more" asks for more than 200). */
export function parseSold(raw: unknown, max = 200): Sold[] {
  return arr(raw, max).flatMap((r) => {
    const o = obj(r), rule = str(o?.rule, 80), symbol = str(o?.symbol, 12), closed = str(o?.closed_session, 10), qty = num(o?.qty), cost = num(o?.avg_cost), dividends = num(o?.dividends) ?? 0, pnl = num(o?.pnl_usd);
    const total = pnl === null ? null : cents(pnl + dividends), ps = total === null || qty === null ? undefined : parts(o?.sales, qty, total, dividends);
    return o && rule && symbol && closed && qty !== null && cost !== null
      ? [{ rule, symbol, opened: str(o.opened_session, 10), closed, qty, avgCost: cost, exitPx: num(o.exit_px), pnl: total, dividends, ...(ps ? { parts: ps } : {}),
        days: num(o.days_held), reason: str(o.reason, 40) }] : [];
  });
}
/** W4-03 (#1186): a closed holding's share count. Before migration 0067 a sale during the session came back with 0
 *  shares: never print "0 sh" for a holding that was sold. */
/** #1333 a: a closed holding's result as a share of what it cost; null when the cost or the shares are not booked. */
export const soldPct = (x: Pick<Sold, "pnl" | "qty" | "avgCost">) => (x.pnl !== null && x.qty > 0 && x.avgCost > 0 ? (x.pnl / (x.qty * x.avgCost)) * 100 : null);
export const soldQtyText = (qty: number) => (qty > 0 ? shares(qty) : "shares not booked"); // #1328: spelled out
const REASON: Record<string, string> = { rank: "fell out of the top ranks", rank_below_cutoff: "fell out of the top ranks", trend: "fell below its average",
  below_average: "fell below its average", gap: "a big daily move", stop: "safety stop", book_drawdown: "the pot reached its stop line",
  run_drawdown: "the run reached its stop line", flatten_and_stop: "you sold everything and ended the run", flatten: "sold everything", cash_merger: "taken over for cash",
  // a Custom rule's own exits (engine/daily.py PRICE_EXITS, engine/ledger.py PART_SALES), by the builder's names
  stop_loss: "stop loss", stop_swings: "stop by its own swings", break_even: "no loss after a gain: back at what you paid", trailing_stop: "trailing stop",
  take_profit: "take profit", resize: "trimmed to its size", max_hold: "longest time held", weak_market: "sell everything when the market is weak",
  half_stop: "stop loss: half sold", half_profit: "take profit: half sold", third_profit: "take profit: a third sold",
  // #884 (W-7): the two sales a fail-safe makes while the engine is down (lib/tapesales.ts)
  watchdog_close: `closed by the backup guard while ${NAME} was down`, failsafe_stop: `last-resort stop filled while ${NAME} was down` };
export const reasonText = (code: string | null) => (code ? REASON[code] ?? code.replace(/_/g, " ") : "sold");
/** Why the rule buys or adds: the entry codes, in words. */
const BUY: Record<string, string> = { rank: "in the top ranks", size_check: "back to its size", resize: "back to its size" };
export const buyText = (code: string | null) => (code ? BUY[code] ?? code.replace(/_/g, " ") : "");
