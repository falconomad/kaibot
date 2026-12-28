// R8-APP-3: where an order of the plan stands, in words that stay true once its close is over, and why one was not sent
// (kb_multiday_plan's `held`, from 0124; an older database sends none).
import { etParts } from "../../api/_extsession";
import { NAME } from "../brand/brand";
import type { Overview, Run } from "./api";
import { runOver } from "./endline";
import { type BuyStop, type Limit, type Plan, type PlanOrder, STATE_TEXT, partText } from "./multiday";
import { saleAsked } from "./nextaction";
import { closeMin } from "./nyse";

/** The close these orders were for is over. */
export function closeOver(fillsAt: string | null | undefined, now: Date = new Date()): boolean {
  if (!fillsAt) return false;
  const et = etParts(+now);
  return fillsAt < et.date || (fillsAt === et.date && et.min >= closeMin(et.date));
}
/** Why the engine did not send an order: `multi_day_orders`' `skipped` and `withheld` (engine/targets.py, engine/live_daily.py
 *  `_Gate.allows`, engine/core.py `_hold_entry_blocks`, engine/execution.py), in words with one "was" or "were" (R9-APP-1). */
const WHY: [RegExp, string][] = [
  [/^the run was paused or had ended$/, "the run was paused or had ended"], // 0124, of an ended run whose engine did not say which
  [/^(the run is paused|no running run)$/, "buying was paused"], // the second: engines up to 25 Dec 2026, for a pause
  [/^(halted: |daily stop$)/, "buying was stopped"],
  [/^(new run|flatten and stop) (pending|failed)/, "the holdings were being sold"],
  [/^config refused/, "a saved setting was refused"],
  [/^(lease unverified|clock skew|session start incomplete|the book's equity or limits)/, "an engine check was not passed"],
  [/^(data checks? |market data: |no fresh price for |the price of .* moved by a split)/, "a data check was not passed"],
  [/^(the corporate actions of |a corporate action |a split of |Alpaca has not credited )/, "a split or dividend was not booked"],
  [/^(account (could not be read|not clean)|broker positions unreadable|open orders unreadable|the paper account is restricted|shorting is on)/, "the account was not confirmed"],
  [/^(ledger and broker differ|not reconciled yet|unresolved .* difference|an open share difference)/, "the books were not confirmed"],
  [/^(a fill the venue reported|order \S+ (is|was) |unconfirmed order|an unread buy|an order of an earlier session|an open (buy|sell) market or stop order)/, "another order was not settled"],
  [/^\S+: only a fraction of a share/, "only part of a share was left"],
  [/^the send window is over|^\S+: (near-close|closing-auction) orders go in/, "the send time was over"],
  [/^the pass cap/, "the order limit was reached"],
  [/^the stock is halted/, "trading in the stock was halted"],
  [/^(no (price|fresh)|cash: (no price|a working buy has no price))/, "there was no fresh price"],
  [/^moved /, "its price was too far off"],
  [/^cash: .*waiting until/, "the sales were not filled yet"],
  [/^cash: .*the room is \$/, "the cash was not enough"],
  [/^(order value|\w+ (ceiling|limit): )/, "a holding limit was reached"],
];
/** The engine's reason in plain words; null for one these words do not know: then only "not sent" is said, which is true. */
export const heldWhy = (held: string) => { const t = held.replace(/^(entries blocked|withheld|held): /, ""); return WHY.find(([is]) => is.test(t))?.[1] ?? null; };
export const notSent = (held: string, over = true) => { const w = heldWhy(held); return `not sent${over ? "" : " so far"}${w ? `: ${over ? w : w.replace(/\bwas\b/, "is").replace(/\bwere\b/, "are").replace(/\bhad\b/, "has")}` : ""}`; };
export function stateText(o: PlanOrder, fillsAt: string | null | undefined, now: Date = new Date()): string {
  const over = closeOver(fillsAt, now);
  if (o.held && ["planned", "deferred"].includes(o.state)) return notSent(o.held, over);
  // an order at the broker can still be booked in the minutes after the close: on its own day it is not called unfilled
  if (over && (["planned", "deferred"].includes(o.state) || (o.state === "working" && fillsAt! < etParts(+now).date))) return "not filled";
  if (o.got !== undefined) return `${partText(o.got, Math.abs(o.sharesTarget - o.sharesNow), o.sharesTarget > o.sharesNow)}${over ? "" : " so far"}`;
  return STATE_TEXT[o.state];
}
/** R46-WEB-1: the run as withStop is to read it. At its own end line the engine sells everything and takes no trade any more, but the
 *  run's row stays "running" (the push: 0134 kaibot.notify_run_state). */
export const planRun = (run: Run, overview: Pick<Overview, "heartbeat"> | null | undefined): Pick<Run, "status" | "unsure"> => (runOver(overview, run.id) ? { status: "ended" } : run);
/** R23-APP-1: the plans with why no buy of theirs goes out as things stand: everything is to be sold (asked, not carried out yet: the
 *  command can still be refused), the run has ended, or it is paused. The push says the same (0131 kaibot.notify_handle). An order
 *  that is not at the broker says so too. A plan whose close is over is not explained by what was asked since. */
export function withStop(plans: Plan[], run: Pick<Run, "status" | "unsure">, pending: readonly { kind: string }[] | null | undefined, now: Date = new Date()): Plan[] {
  const sale = saleAsked(pending)?.kind;
  return plans.map((p) => {
    const over = closeOver(p.fillsAt, now), stop: BuyStop | null = !["scheduled", "running", "paused"].includes(run.status) ? "ended" : over ? null
      : sale ? (sale === "new_run" ? sale : "sale") : run.status === "paused" && !run.unsure ? "paused" : null;
    const held = over || !stop || stop === "paused" ? null : stop === "ended" ? "the run was paused or had ended" : "flatten and stop pending";
    return !stop ? p : { ...p, stop, orders: held ? p.orders.map((o) => (!o.held && o.sharesTarget > o.sharesNow && ["planned", "deferred"].includes(o.state) ? { ...o, held } : o)) : p.orders };
  });
}
export const STOP_ROW = { sale: "everything is to be sold, as you asked", new_run: "everything is to be sold, for the new run", ended: "the run has ended" };
const WAITS = "While that waits, this run buys nothing.";
export const STOP_TEXT = { sale: `You asked ${NAME} to sell everything. ${WAITS}`, new_run: `You asked for a new run: ${NAME} is to sell everything first. ${WAITS}`, ended: "The run has ended: nothing of this decision is sent." };
const some = (xs: string[]) => `${xs.slice(0, 6).join(", ")}${xs.length > 6 ? ` +${xs.length - 6}` : ""}`;
/** R30-APP-1: a limit's row words and sentence; the push says the same (0133 kaibot.limit_words). */
const LIMIT: Record<string, [string, string]> = {
  stocks: ["the limit for stocks was reached", "The limit for money in stocks was reached."], cash: ["the cash was used up", "The cash was used up, apart from the reserve the rule keeps."],
  sector: ["its sector was at the limit", "The limit for one sector was reached."], places: ["all places were taken", "All places for stocks were taken."],
  market: ["the market was weak", "The rule buys nothing while the market is weak."], loss: ["a limit was reached", "The limit for a loss overnight was reached."],
  one: ["a limit was reached", "The limit for one stock was reached."], trade: ["too little is traded", "Too little is traded for an order of this size."], data: ["price data was missing", "The price data was not complete."] };
/** R50-WEB-1: the market is weak, so the decision names no buy at all (0137). */
const isWeak = (l: Limit) => l.why === "weak", WAS_WEAK = "The market was weak: the rule bought nothing new.";
const limitText = (l: Limit) => isWeak(l) ? WAS_WEAK : `Not ${l.add ? "added to" : "bought"}: ${some(l.symbols)}. ${l.pct ? `Stocks were ${l.pct}% of the pot, the limit is ${l.max}%.` : LIMIT[l.why]?.[1] ?? "A limit of the rule left no room."}`;
/** Before the orders: the names it may still buy, and why the others are not bought as things stand. `room`: a limit is passed, but in a week
 *  that adjusts sizes the trims go first and can make room, so no buy is called off (the push: 0133 kaibot.limit_words). */
export function mayBuy(p: Pick<Plan, "buySoon" | "limits">): { names: string[]; text: string[]; room?: string; /** the row's words for no buy at all */ why?: string } {
  const ls = p.limits ?? [], all = ls.some((l) => l.why !== "sector");
  const own = ls.find((l) => l.text)?.text;
  if (own) return { names: [], why: own.charAt(0).toLowerCase() + own.slice(1), text: [`${own}.`] }; // R53-WEB-1: "Your rule paused buying: the pot fell 2% or more this month"
  if (ls.some(isWeak)) return { names: [], why: "the market is weak", text: ["The market is weak: the rule buys nothing new."] };
  const full = ls.find((l) => l.why === "places")?.symbols; // R54-WEB-2 (0139): nothing is sold and no place is free, as the push says
  if (full) return { names: [], why: "all places for stocks are taken", text: [`${some(full)} ${full.length > 1 ? "are" : "is"} not bought: all places for stocks are taken.`] };
  if (ls[0]?.resize) return { names: p.buySoon ?? [], text: [], room: "the size changes make room" };
  return { names: all ? [] : (p.buySoon ?? []).filter((s) => !ls.some((l) => l.symbols.includes(s))),
    text: ls.map(({ why, symbols: { length: n }, symbols, pct, max }) => `${some(symbols)} ${n > 1 ? "are" : "is"} not bought while ${why === "stocks" ? `stocks are ${pct}% of the pot and the limit is ${max}%.`
      : why === "cash" ? "the cash is used up, apart from the reserve the rule keeps." : `${n > 1 ? "their sector is" : "its sector is"} over the limit of ${max}%.`}`) };
}
/** R15-APP-4, R15-APP-6, round 16: why buys that were decided have no order in the plan, from 0126 and 0127; an older database says
 *  nothing. The push says the same (0127 kaibot.plan_left_out). `short`: the row's few words. Null: nothing was left out.
 *  R30-APP-1: and the limits, from 0133, once the plan is sized (before that: mayBuy). */
export function leftOut(p: Pick<Plan, "paused" | "unaffordable" | "overOrders" | "limits" | "sized">): { short: string; text: string[] } | null {
  const few = p.unaffordable ?? [], over = p.overOrders ?? [], limit = p.paused && { week_loss: "for a week's loss", month_loss: "for a month's loss", losing_sales: "of losing sales in a row" }[p.paused];
  const limits = p.sized ? p.limits ?? [] : [];
  const text = [...(limit ? [`Your rule had paused buying: its limit ${limit} was reached.`] : []),
    ...(over.length ? [`Not bought: ${over.join(", ")}: your rule's limit of orders a day.`] : []),
    ...(few.length ? [`Not bought: ${few.join(", ")}. One share costs more than the rule puts in a stock with this pot.`] : []), ...limits.map(limitText)];
  return text.length ? { short: [limit ? "your rule had paused buying" : "", over.length ? `over your rule's limit of orders: ${some(over)}` : "", few.length ? `too dear for this pot: ${some(few)}` : "", ...limits.map((l) => (l.add ? "" : isWeak(l) ? "the market was weak" : `${LIMIT[l.why]?.[0] ?? "a limit was reached"}: ${some(l.symbols)}`))].filter(Boolean).join(" · "), text } : null;
}
