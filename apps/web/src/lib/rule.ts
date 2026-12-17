// The Rule page (R1) and the Change level sheet (R2): docs/design/rule_page.md, issues #1339 and #1340 (epic #1337).
// Pure: unit-tested in rule.test.ts. Every figure comes from what the page already has (the level's limits in
// lib/model.ts BOOK_LEVELS, the heartbeat's book line, the pot, the market calendar); nothing here invents a figure.
// Where a field has no data source yet (the number of ideas tested, the review date, what a lower level does to the
// stocks already held: hand-off #1353) the page says "not available yet".
import { NAME } from "../brand/brand";
import type { Level } from "./api";
import { BOOK_LEVELS, LEVELS } from "./model";
import { addDays, isTradingDay, OPEN_MIN, sendFromMin, sendUntilMin } from "./nyse";
import { clock, dateWord } from "./fmt";
import { etAt, etInstant } from "./nextaction";

export const NOT_YET = "not available yet";

/** The levels in their order on screen (lowest first). */
export const LEVEL_ORDER: readonly Level[] = ["conservative", "balanced", "aggressive"];

/** The rule card's five lines, from the pre-registration (docs/prereg/trend_momentum.md section 2; the near-close
 *  orders of Amendment 10; the rule's own loop of Amendment 26). `orderClock` is the time of the weekly orders in
 *  the viewer's clock with New York's ("21:50 (15:50 ET)"). */
export function ruleLines(orderClock: string): { label: string; text: string }[] {
  return [
    { label: "Picks from", text: "the S&P 500 stocks that cost at least $5 and trade at least $50 million a day on average" },
    { label: "Looks for", text: "the strongest and steadiest rises over the last 90 trading days (about four months)" },
    { label: "Holds", text: "up to 30 stocks, bought from the top fifth of the list. It sells a stock when it leaves the top fifth, "
      + "closes below its 100-day average, or has moved more than 15% in one day within those 90 days" },
    { label: "Decides", text: `once a week, after Tuesday's close. Orders go out on Wednesday near the close: ${orderClock}` },
    { label: "Stays out when", text: "SPY is below its 200-day average: then it buys nothing new and keeps what it holds" },
  ];
}

/** What the owner cannot change (spec 2.1 block 3), as locked rows; the group ends with one "Why" sentence. */
export const LOCKED_ROWS: { label: string; value: string }[] = [
  { label: "How much of each stock", value: "from the level and each stock's daily swings" },
  { label: "When to sell", value: "the three conditions of the rule above" },
  { label: "Order type and time", value: "a market order near the close" },
  { label: "Sector limit", value: "no sector above 40% of the pot" },
];
export const LOCKED_WHY = "Why: these were tested together with the rule. Changing one by hand would make the test meaningless.";

/** The pot times a share, rounded to the thousand (spec 3.1: "about $93,000"). */
export function about(pot: number, pct: number): number {
  return Math.round((pot * pct) / 100 / 1000) * 1000;
}
const usd0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
export const aboutText = (pot: number, pct: number) => `about ${usd0.format(about(pot, pct))}`;
/** One decimal, no trailing ".0" ("3.2%", "27%"). */
export const pct1 = (v: number) => `${Number(v.toFixed(1))}%`;

export interface LevelLimits { capPct: number; namePct: number; sectorPct: number; endPct: number }
/** A level's limits: lib/model.ts BOOK_LEVELS (mirrors config/profiles.yaml, tested there), the engine's own end line
 *  for the current level where the heartbeat sends it. */
export function levelLimits(level: Level, endPct?: number | null): LevelLimits {
  const b = BOOK_LEVELS[level];
  return { capPct: b.capPct, namePct: b.namePct, sectorPct: b.sectorPct, endPct: endPct ?? b.endPct };
}

/** The level card's lines (spec 2.3, "What you can change"). */
export function levelCardLines(level: Level, pot: number | null, endPct?: number | null) {
  const l = levelLimits(level, endPct);
  const money = pot !== null && Number.isFinite(pot) && pot > 0 ? ` (${aboutText(pot, l.capPct)})` : "";
  return {
    invested: `Up to ${l.capPct}% of the pot in stocks${money}`,
    caps: `No stock above ${l.namePct}% · no sector above ${l.sectorPct}%`,
    end: `${NAME} ends this rule if the pot falls ${pct1(l.endPct)} below its peak.`,
  };
}

/** A level's two lines in the Change level sheet (spec 3). */
export function levelOptionLines(level: Level, pot: number | null): [string, string] {
  const l = levelLimits(level);
  const money = pot !== null && Number.isFinite(pot) && pot > 0 ? ` (${aboutText(pot, l.capPct)})` : "";
  return [`Up to ${l.capPct}% of the pot in stocks${money}.`, `No stock above ${l.namePct}%. Ends the rule at ${l.endPct}% below the peak.`];
}
export const levelName = (l: Level) => LEVELS[l].name;

/** Spec 3: "The pot is 3.2% below its peak. At Steady the rule would end at 13%." Only when the new level's line is
 *  closer than twice the current fall. When the pot is already past the new line, the engine ends the rule in the
 *  next session and sells every stock (#1353 section 1, engine/book_risk.py _book_end): the sheet says so in red. */
export function endLineNote(fallPct: number | null, level: Level): string | null {
  if (fallPct === null || !(fallPct > 0)) return null;
  const end = BOOK_LEVELS[level].endPct;
  if (endsRule(fallPct, level)) return `The pot is ${pct1(fallPct)} below its peak: at ${levelName(level)} ${NAME} ends this rule in the next session and sells every stock.`;
  if (end >= 2 * fallPct) return null;
  return `The pot is ${pct1(fallPct)} below its peak. At ${levelName(level)} the rule would end at ${end}%.`;
}

/** The new level's end line is already passed: choosing it ends the rule (the sheet's confirm turns destructive). */
export const endsRule = (fallPct: number | null, level: Level): boolean =>
  fallPct !== null && fallPct > 0 && fallPct >= BOOK_LEVELS[level].endPct;

/** What a level change does to the stocks already held, from Backend's answer on #1353 (engine code at 9dcb0eb:
 *  risk/portfolio.py, strategies/momentum.py resize weeks). Lowering never forces a sale by itself. */
export function holdingsEffect(from: Level, to: Level): string {
  if (from === to) return `${NAME} keeps the stocks it holds and sells them only as the rule says.`;
  const lower = LEVEL_ORDER.indexOf(to) < LEVEL_ORDER.indexOf(from);
  return lower
    ? `${NAME} keeps the stocks it holds and sells them only as the rule says. It buys nothing new while the stocks are above the new limit for money in stocks. A stock above the new per-stock limit is cut to it at the next resize week (every second Wednesday).`
    : `${NAME} keeps the stocks it holds. It has more room for buys from the next weekly orders; a held stock is sized up only at a resize week (every second Wednesday).`;
}
/** The sheet's line before a level is chosen. */
export const HOLDINGS_EFFECT = `${NAME} keeps the stocks it holds and sells them only as the rule says. A lower level buys nothing new while the stocks are above its limit for money in stocks, and cuts a stock above its per-stock limit at the next resize week (every second Wednesday).`;

// ---------------------------------------------------------------- dates

/** The session a level change applies from: the engine writes the broker clock's next open (engine/core.py
 *  _next_session_date). Before today's open that is today; afterwards the next trading day. `nextOpen`: the
 *  heartbeat's `next_open`, used when it lies ahead. */
export function levelFrom(now: number, nextOpen?: unknown): string {
  const t = typeof nextOpen === "string" ? Date.parse(nextOpen) : NaN;
  if (Number.isFinite(t) && t > now) return etAt(t).day;
  const et = etAt(now);
  if (isTradingDay(et.day) && et.min < OPEN_MIN) return et.day;
  let d = addDays(et.day, 1);
  for (let i = 0; i < 14 && !isTradingDay(d); i++) d = addDays(d, 1);
  return d;
}

const noon = (d: string) => new Date(`${d}T12:00:00Z`);
const wd = (d: string) => noon(d).getUTCDay();
const monday = (d: string) => addDays(d, -((wd(d) + 6) % 7));

/** The next weekly orders of the rule and the decision before them (spec 2.1 block 4): orders go out on the first
 *  session of a week that falls on a Wednesday or later (strategies/momentum.py is_weekly_decision), in its send
 *  window; the decision reads the close of the session before. `sessions`: trading days from today
 *  (lib/nextaction.ts sessionsFrom). */
export function nextWeekly(now: number, sessions: string[]): { decide: string; send: string } | null {
  const et = etAt(now);
  const open = (d: string) => d > et.day || (d === et.day && et.min < sendUntilMin(d));
  const seen = new Set<string>();
  for (const d of sessions) {
    const wk = monday(d);
    if (wd(d) < 3 || seen.has(wk)) continue;
    seen.add(wk);
    // the first session of that week on Wednesday or later is the fill day; a later session the same week is not
    const first = sessions.find((s) => monday(s) === wk && wd(s) >= 3) ?? d;
    if (first !== d || !open(d)) continue;
    let before = addDays(d, -1);
    // a day the calendar covers counts only if it lists it; before the calendar's first day, NYSE days
    const closed = (x: string) => !isTradingDay(x) || (x >= sessions[0] && !sessions.includes(x));
    for (let i = 0; i < 14 && closed(before); i++) before = addDays(before, -1);
    return { decide: before, send: d };
  }
  return null;
}

/** "21:50 (15:50 ET)" for the send window's start on day `d`. */
export const sendClock = (d: string, zone?: string) => clock(new Date(etInstant(d, sendFromMin(d))), zone);
export const dayWord = (d: string) => dateWord(d);

// ---------------------------------------------------------------- the receipt (spec 3.2)

export type ReceiptStep = "sent" | "applied" | "offline" | "not_applied";
/** W6-12 (#1598): how long after the engine took the command off its queue the page waits for the run's levels to show
 *  it, before it says the change was not applied (the engine refused it). */
export const NOT_APPLIED_AFTER_MS = 60_000;
export function receiptText(step: ReceiptStep, at: string, scheduled: string | null): string {
  if (step === "applied") return `Done at ${at}.${scheduled ? ` ${scheduled}.` : ""}`;
  if (step === "not_applied") return `Sent at ${at}, but not applied: ${NAME} took it off the queue without changing the level. Look at Safety's log, or try again.`;
  if (step === "offline") return `Sent at ${at}. ${NAME} is not running; it picks this up when it is back.`;
  return `Sent at ${at}. Waiting for ${NAME} to pick it up.`;
}
/** "Hunter today · Balanced from Mon 14 Dec" */
export const scheduledText = (current: Level, next: { level: Level; from_session: string }) =>
  `${levelName(current)} today · ${levelName(next.level)} from ${dateWord(next.from_session)}`;
