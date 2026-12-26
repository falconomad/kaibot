// The table of R10-APP-1 (carriedweek.dom.test.tsx; the phones' auditloop10.test.tsx): the engine's week and what a page says of it.
import WEEK from "./carried.week.fixture.json";
import { parseBook } from "./book";

export interface Moment { now: string; status: string; block: string | null; plan: { rules: Record<string, unknown>[] }; book: unknown; ledger: never; events: unknown[] }
export const MOMENTS = ["Thu 10:31", "Thu 15:46", "Thu 15:52", "Thu 15:56", "Thu 16:03", "Thu 16:30", "Thu 20:30", "Fri 10:31", "Fri 15:52", "Fri 20:30", "Sat 12:00"] as const;
export type When = (typeof MOMENTS)[number];

/** A moment holds only what changed since the one before it; the first is Wednesday evening. Saturday is Friday evening, read later. */
export function momentOf(v: string, w: When): Moment {
  const list = (WEEK as unknown as Record<string, Partial<Moment>[]>)[v], i = MOMENTS.indexOf(w);
  const m = Object.assign({}, ...list.slice(0, i + 2)) as Moment;
  return w === "Sat 12:00" ? { ...m, now: "2026-12-19T17:00:00Z" } : m;
}
/** `older`: as a database before 0124 answers. */
export function seedsOf(m: Moment, older = false) {
  const plan = !older ? m.plan : { rules: m.plan.rules.map(({ last: _l, ...r }) => ({ ...r, orders: (r.orders as Record<string, unknown>[]).map(({ held: _h, ...o }) => o) })) };
  return [{ key: ["health"], data: { now: m.now, events: m.events, heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["md-plan", 3], data: plan },
    { key: ["book", 3], data: parseBook(m.book, 3) }, { key: ["trades", 3, 0], data: { total: 0, rows: [] } }, { key: ["tape", 3], data: { pages: [[]], pageParams: [undefined] } }, { key: ["md-sold", 3, 50], data: [] }];
}

type Said = readonly [xom: string, nee: string, plan: string];
const buy = (tail: string) => `Buy 5 shares · carried from Wed 16 Dec${tail}`;
const FILLED = buy(", bought at today's close filled"), SENT = buy(", sent again at today's close carried"), EXPIRED = "5 shares not filled · expired at the close not filled", GONE = buy(" not filled");
const HELD = (why: string) => buy(` not sent so far: buying is ${why}`), WAS = (why: string) => buy(` not sent: buying was ${why}`);
const none: Said = ["", "", "0 of 2 buys filled, 2 not sent: buying was paused"], done: Said = ["", "", "2 of 2 buys filled"], short: Said = ["", "", "0 of 2 buys filled, rest not filled"];
const both = (s: string, plan: string): Said => [s, s, plan];
const all = both(FILLED, "2 of 2 buys filled"), sent = both(SENT, "0 of 2 buys filled, 2 carried into today's close"), expired = both(EXPIRED, "0 of 2 buys filled, 2 expired at the close"), gone = both(GONE, "0 of 2 buys filled, rest not filled");
const held = (why: string) => both(HELD(why), `0 of 2 buys filled, 2 not sent so far: buying is ${why}`), was = (why: string) => both(WAS(why), `0 of 2 buys filled, 2 not sent: buying was ${why}`);
/** In the order of MOMENTS. Resumed on Thu 10:01 unless it says paused. */
const week = (...s: Said[]) => Object.fromEntries(MOMENTS.map((w, i) => [w, s[i]])) as Record<When, Said>;
const stopped = week(none, none, held("stopped"), held("stopped"), was("stopped"), was("stopped"), was("stopped"), ["", "", "0 of 2 buys filled, 2 not sent: buying was stopped"], all, all, done);
const paused = week(none, none, held("paused"), held("paused"), was("paused"), was("paused"), was("paused"), none, held("paused"), was("paused"), none);
export const SAID: Record<string, Record<When, Said>> = {
  /** both bought at once on Thursday */ all: week(none, none, all, all, all, all, all, done, done, done, done),
  /** NEE filled for 3 of 5, the rest on Friday */ some: week(none, none, ...Array<Said>(2).fill([FILLED, buy(", 3 of 5 bought carried"), "2 of 2 buys filled, 1 in part"]), ...Array<Said>(3).fill([FILLED, "2 shares not filled · expired at the close 3 of 5 bought", "2 of 2 buys filled, 1 in part"]), ["", "", "2 of 2 buys filled, 1 in part"],
    ...Array<Said>(2).fill(["", "Add 2 shares · carried from Wed 16 Dec, bought at today's close filled", "2 of 2 buys filled"]), done),
  /** NEE found no seller on Thursday */ one: week(none, none, ...Array<Said>(2).fill([FILLED, SENT, "1 of 2 buys filled, 1 carried into today's close"]), ...Array<Said>(3).fill([FILLED, EXPIRED, "1 of 2 buys filled, 1 expired at the close"]), ["", "", "1 of 2 buys filled, rest not filled"],
    ...Array<Said>(2).fill(["", FILLED, "2 of 2 buys filled"]), done),
  /** neither did */ none: week(none, none, sent, sent, expired, expired, expired, short, all, all, done),
  /** the same, and paused at 15:59, after they were sent: that pause says nothing of Thursday */ nonep: week(none, none, sent, sent, expired, expired, expired, short, held("paused"), was("paused"), none),
  /** never resumed */ paused, /** the same with the engine that says "the run is paused" */ pausedn: paused,
  /** resumed inside the send window, 15:54 */ soon: week(none, none, held("paused"), all, all, all, all, done, done, done, done),
  /** a safety stop on Thursday; over on Friday */ halted: stopped, /** the daily stop */ blocked: stopped,
  /** everything sold and the run ended before the window */ sold: week(none, none, none, none, none, none, none, none, none, none, none),
  /** bought, then everything sold and the run ended at 15:59 */ ended: week(none, none, all, all, all, all, all, done, done, done, done),
  /** sent, then "Sell everything" at 15:55 canceled them */ cut: week(none, none, sent, gone, gone, gone, gone, short, short, short, short),
};
