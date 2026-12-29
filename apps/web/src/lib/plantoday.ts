// Product, 24 Nov 2026: Home and Positions show only what matters now. A multi-day plan is shown as planned orders
// only while its fill session is the US session of today (New York date, not the phone's) or a later one (before the
// open, the next session's plan). A plan whose fill session is over is history: it never shows as "planned buys", and
// its unfilled orders never appear in a list of planned or open orders. On Activity it becomes one quiet line,
// "Last plan (18 Nov): 7 of 37 buys filled, 30 expired at the close", counted from what the dashboard already reads
// (kb_multiday_plan's order states, the `multi_day_unfilled` events, kb_book). Pure: unit-tested in plantoday.test.ts.
// QA on #620 / Product, 24 Nov 2026: under #366 a past plan's short buys are carried and sent again at later closes
// until the next decision. A buy the engine carries into TODAY's session (a `multi_day_carry` event of today) is a
// current order: it shows in today's list ("carried from 18 Nov, sent again at today's close") and is kept out of the
// last plan's expired / not-filled count. Before today's carry event (it comes in the near-close window) there is no
// record that a buy is carried today, so it stays hidden.
// #621: while the market filter is off no carried buy is sent; the card then says "Carried buys on hold — market
// filter off" (carryHold), never "sent again at today's close".
// R10-APP-1: the engine writes `multi_day_carry` before it looks whether buying is allowed, so that event alone says neither
// that the buy goes out nor that it is still open. What became of it is in the plan's `last` (kb_multiday_plan, from 0124)
// and in the book; a pause of now says nothing about an earlier close.
import type { Overview, Run } from "./api";
import type { Book } from "./book";
import type { Carry } from "./carry";
import type { Unfilled } from "./unfilled";
import { engineBlock } from "./entryblock";
import { engineDetail } from "./experiment";
import type { OrderState, Plan, PlanOrder } from "./multiday";
import { etParts } from "../../api/_extsession";
import { dateWord } from "./fmt";
import { closeMin } from "./nyse";
import { closeOver, notSent } from "./planwords";

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const ET_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });

/** The US session date (America/New_York) at `now`: "2026-11-24". 00:30 in Berlin is still the evening before there. */
export const sessionDate = (now: Date = new Date()) => ET_DAY.format(now);

/** True for a plan of today's session or a later one. A plan without a readable fill session is not shown: nothing
 *  says it is today's. */
export function isCurrentPlan(plan: Pick<Plan, "fillsAt">, today: string): boolean {
  return !!plan.fillsAt && DATE.test(plan.fillsAt) && plan.fillsAt >= today;
}

/** The plans to show as planned orders now (Home, Positions). */
export const currentPlans = <P extends Pick<Plan, "fillsAt">>(plans: P[], today: string): P[] => plans.filter((p) => isCurrentPlan(p, today));

const isBuy = (o: PlanOrder) => (o.action === "buy" || o.action === "resize") && o.sharesTarget > o.sharesNow;
const shortDay = (d: string) => dateWord(d); // #1328

/** A past plan's buy carried into today's session: shown as a current order. */
export interface CarriedBuy { rule: string; symbol: string; from: string; held: number; target: number; why: string | null;
  /** what became of it (R10-APP-1); absent: it is on its way, or goes out at today's close */ state?: Exclude<OrderState, "working">;
  /** the engine's reason, of one not sent */ reason?: string; /** shares of it bought so far, short of the target */ got?: number;
  /** not bought, and why is not known: `over`, its close is over; `now`, buying is stopped at this moment */ open?: "over" | "now" }
/** What carriedToday looks at besides the plan and the carry events. `book`: as held now (lib/book.heldBook). `stopped`: buying
 *  stands still at this moment (paused, or a block of the engine's); `ended`: the run is over, or is being sold (its open orders are canceled). */
export interface CarryNow { book?: Book | null; stopped?: boolean; ended?: boolean; now?: Date }
/** The same for Portfolio and Activity. `book`: as held now. */
export const carryNow = (run: Pick<Run, "status">, overview: Overview | undefined, book: Book | null | undefined): CarryNow => {
  const block = engineBlock(engineDetail(overview?.heartbeat)).code;
  return { book, now: new Date(), ended: ["ended", "stopped"].includes(run.status) || block === "command_selling", stopped: run.status === "paused" || (block !== null && block !== "market_filter_off") }; // the filter is no block: carryHold says it
};
const heldOf = (book: Book | null | undefined, rule: string, symbol: string) =>
  [...(book?.positions ?? []), ...(book?.now?.bought ?? [])].filter((p) => p.rule === rule && p.symbol === symbol).reduce((a, p) => a + p.qty, 0);
const boughtOf = (p: Plan, symbol: string) => Number(p.last?.bought[symbol]) || 0;
/** a fill at the close is booked in the minutes after it: until then an order that was sent is not called unfilled */
const BOOKED_MIN = 20;

/** A test for the carry events of plan `p`: its rule, and its fill session as their `of`. QA on #626 / #627: after a
 *  late send (M9 1.4, its event has `late_of` = the fill session) the carry-overs name the late send's session as their
 *  `of` (engine/live_daily.py `_carry`: the plan's own session); they are this plan's too. */
function carryOf(p: Plan, carries: Carry[]): (x: Carry) => boolean {
  const late = carries.find((x) => x.rule === p.rule && x.lateOf === p.fillsAt && x.session > p.fillsAt!)?.session;
  return (x) => x.rule === p.rule && (!x.of || x.of === p.fillsAt || (!!late && x.of === late));
}

/** The buys of plans whose fill session is over that a carry event of `today` tries again at today's close, and how each stands. */
export function carriedToday(plans: Plan[], carries: Carry[], today: string, at: CarryNow = {}): CarriedBuy[] {
  const et = at.now ? etParts(+at.now) : null, over = !!at.ended || (!!et && (et.date > today || et.min >= closeMin(today) + BOOKED_MIN));
  return plans.filter((p) => p.fillsAt && DATE.test(p.fillsAt) && p.fillsAt < today).flatMap((p) => {
    if (at.ended && !p.last) return []; // sold already: without the record nobody can say whether it was bought first
    const ofP = carryOf(p, carries);
    const c = carries.find((x) => x.session === today && ofP(x));
    return (c?.carried ?? []).filter((x) => x.target > x.held).map((x): CarriedBuy => {
      const o = p.orders.find((y) => y.symbol === x.symbol), l = p.last, sent = l?.session === today ? l.sent[x.symbol] : undefined;
      const buy = { rule: p.rule, symbol: x.symbol, from: p.fillsAt!, held: x.held, target: x.target, why: o?.why ?? null };
      const have = Math.max(heldOf(at.book, p.rule, x.symbol), l ? (o?.sharesNow ?? 0) + boughtOf(p, x.symbol) : 0);
      if (have >= x.target) return { ...buy, state: "filled" };
      const got = have > x.held ? { got: have - x.held } : {};
      if (sent === "rejected") return { ...buy, ...got, state: "refused" };
      // a day whose try says word for word what the one before it said has no record of its own: that reason still holds
      const reason = sent === undefined ? l?.held[x.symbol] : undefined;
      if (typeof reason === "string") return { ...buy, ...got, state: "planned", reason };
      const open = over ? "over" as const : at.stopped && sent === undefined ? "now" as const : undefined;
      return { ...buy, ...got, ...(open ? { open } : {}) };
    });
  });
}
/** "carried from 18 Nov, sent again at today's close" */
export const carriedText = (c: Pick<CarriedBuy, "from"> & Partial<CarriedBuy>) => `carried from ${shortDay(c.from)}${c.state === "filled" ? ", bought at today's close"
  : c.got ? `, ${c.got} of ${c.target! - c.held!} bought` : c.state || c.open ? "" : ", sent again at today's close"}`;
/** Where one stands whose order is on its way, or of which no more is known. */
export const carriedTag = (c: Partial<CarriedBuy>) => (c.open ? `not filled${c.open === "over" ? "" : " so far"}` : "carried");

/** #621: while the market filter is off (SPY below its 200-day average) the engine sends no carried buy: each
 *  carry-over skips them all with `risk_off` (engine/daily.py carry_targets). The newest past plan of a rule with buys
 *  still short is on hold when its latest carry-over (today's, or before today's near-close window the last one) says
 *  so. The heartbeat does not carry the engine's entry block (ticket E1 / #446), so this reads the carry events only.
 *  Returns the reason in words, or null when nothing says the carried buys are held. */
export function carryHold(plans: Plan[], carries: Carry[], today: string): string | null {
  const latest = new Map<string, Plan>();
  for (const p of plans) {
    if (!p.fillsAt || !DATE.test(p.fillsAt) || p.fillsAt >= today || !p.orders.some(isBuy)) continue;
    const q = latest.get(p.rule);
    if (!q || q.fillsAt! < p.fillsAt) latest.set(p.rule, p);
  }
  for (const p of latest.values()) {
    const ofP = carryOf(p, carries);
    const c = carries.find((x) => x.session > p.fillsAt! && x.session <= today && ofP(x));
    if (c?.riskOff) return "the market was weak at the last check";
  }
  return null;
}
/** "Carried buys on hold — the market was weak at the last check" */
export const carryHoldText = (why: string) => `Carried buys on hold — ${why}`;

export interface LastPlan { rule: string; session: string; buys: number; filled: number; carried: number; expired: number | null; text: string }

/** The newest plan whose fill session is over, in one line; null when there is none (or it had no buys). Buys carried
 *  into today (`carried`, from carriedToday) are current orders: counted apart, never as expired or not filled, as long as
 *  they are on their way. One that was bought counts as filled (also in part, and then it is said: R11-APP-1), one that was not sent says why. */
export function lastPlan(plans: Plan[], unfilled: Unfilled[], book: Book | null | undefined, today: string, carried: CarriedBuy[] = [], now: Date = new Date()): LastPlan | null {
  const past = plans.filter((p) => p.fillsAt && DATE.test(p.fillsAt) && p.fillsAt < today)
    .sort((a, b) => b.fillsAt!.localeCompare(a.fillsAt!))
    .find((p) => p.orders.some(isBuy));
  if (!past) return null;
  const at = past.fillsAt!;
  const buys = past.orders.filter(isBuy);
  const mine = unfilled.filter((u) => u.rule === past.rule && u.side === "buy" && (u.session === null || u.session === at));
  let filled = 0, part = 0, expired = 0, carry = 0;
  const kept: string[] = []; // R8-APP-3: not sent, and why
  for (const o of buys) {
    const u = mine.find((x) => x.symbol === o.symbol);
    const c = carried.find((x) => x.rule === past.rule && x.from === at && x.symbol === o.symbol), l = past.last;
    if (c && c.state !== "filled" && !c.got && c.held <= o.sharesNow) {
      if (c.reason !== undefined) kept.push(notSent(c.reason, closeOver(today, now)));
      else if (unfilled.some((x) => x.rule === c.rule && x.side === "buy" && x.symbol === c.symbol && x.session === today)) expired += 1; // of today's close
      else if (!c.state && !c.open) carry += 1;
      continue;
    }
    // filled, even partly: the order says so, the expiry left shares filled, or the book holds more than before the plan
    const more = Math.max(boughtOf(past, o.symbol), heldOf(book, past.rule, o.symbol) - o.sharesNow);
    if (c || ["filled", "part"].includes(o.state) || (u && u.filled > 0) || more > 0) {
      filled += 1;
      if (l && c?.state !== "filled" && more < o.sharesTarget - o.sharesNow) part += 1; // without the record of what was bought nobody can say
    }
    else if (u) expired += 1;
    else {
      const later = !!l?.session && l.session > at, why = later ? (o.symbol in l.sent ? null : l.held[o.symbol]) : o.held; // the latest try's
      if (typeof why === "string") kept.push(notSent(why));
    }
  }
  const rest = buys.length - filled - carry - kept.length;
  const why = new Set(kept).size === 1 ? kept[0] : "not sent";
  const tail = (carry ? `, ${carry} carried into today's close` : "") + (kept.length ? `, ${kept.length} ${why}` : "") + (rest === 0 ? "" : expired === rest ? `, ${expired} expired at the close`
    : expired > 0 ? `, ${expired} expired at the close, the rest not filled` : ", rest not filled");
  return { rule: past.rule, session: at, buys: buys.length, filled, carried: carry, expired: expired || null,
    text: `Last plan (${shortDay(at)}): ${filled} of ${buys.length} buy${buys.length === 1 ? "" : "s"} filled${part ? `, ${part} in part` : ""}${tail}` };
}
