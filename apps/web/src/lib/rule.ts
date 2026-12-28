// The Rule page (R1) and the Change level sheet (R2): docs/design/rule_page.md, issues #1339 and #1340 (epic #1337).
// Pure: unit-tested in rule.test.ts. Every figure comes from what the page already has (the level's limits in
// lib/model.ts BOOK_LEVELS, the heartbeat's book line, the pot, the market calendar); nothing here invents a figure.
// Where a field has no data source yet (the number of ideas tested, the review date, what a lower level does to the
// stocks already held: hand-off #1353) the page says "not available yet".
import { NAME } from "../brand/brand";
import type { Level } from "./api";
import { BOOK_LEVELS, LEVELS } from "./model";
import { addDays, closeMin, isTradingDay, OPEN_MIN, sendFromMin, sendUntilMin } from "./nyse";
import { clock, dateWord } from "./fmt";
import { capBeside } from "./experiment";
import { date, etAt, etInstant, obj, sessionBefore, str } from "./nextaction";

export const NOT_YET = "not available yet";

/** The levels in their order on screen (lowest first). */
export const LEVEL_ORDER: readonly Level[] = ["conservative", "balanced", "aggressive"];

/** What the owner cannot change (spec 2.1 block 3), as locked rows; the group ends with one "Why" sentence. */
export const LOCKED_ROWS: { label: string; value: string }[] = [
  { label: "How much of each stock", value: "from the level and each stock's daily swings" },
  { label: "When to sell", value: "the three conditions of the rule above" },
  { label: "Order type and time", value: "a market order near the close" },
  { label: "Sector limit", value: "no sector above 40% of the pot" },
];
export const LOCKED_WHY = "Why: these were tested together with the rule. Changing one by hand would make the test meaningless.";

/** The pot times a share, rounded in steps that fit its size (spec 2.4: "about $93,000", "about $2,900", "about $450"): with
 *  thousands for every pot, 30% of $1,000 was "about $0" (R25-APP-1). */
export function about(pot: number, pct: number): number {
  const v = (pot * pct) / 100, step = v >= 20_000 ? 1000 : v >= 1000 ? 100 : 10;
  return Math.round(v / step) * step;
}
const usd0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
export const aboutText = (pot: number, pct: number) => `about ${usd0.format(about(pot, pct))}`;
/** One decimal, no trailing ".0" ("3.2%", "27%"). */
export const pct1 = (v: number) => `${Number(v.toFixed(1))}%`;

export interface LevelLimits { capPct: number; namePct: number; sectorPct: number; endPct: number }
/** The limits a Custom run sets itself: they stand at every level (risk/gate.py custom_book_limits). Off is 100. */
export type OwnLimits = Partial<LevelLimits> & { cashPct?: number };
const OWN: [keyof OwnLimits, string][] = [["capPct", "max_exposure_pct"], ["namePct", "max_name_pct"], ["sectorPct", "max_sector_pct"], ["endPct", "run_end_pct"], ["cashPct", "min_cash_pct"]];
export const ownLimits = (saved: Record<string, unknown>): OwnLimits =>
  Object.fromEntries(OWN.flatMap(([k, key]) => (saved[key] === undefined ? [] : [[k, typeof saved[key] === "number" ? saved[key] : 100]])));
/** A level's limits: lib/model.ts BOOK_LEVELS (mirrors config/profiles.yaml, tested there), the run's own in their place,
 *  the engine's own end line for the current level where the heartbeat sends it. */
export function levelLimits(level: Level, endPct?: number | null, own?: OwnLimits): LevelLimits {
  const b = BOOK_LEVELS[level], l = { capPct: b.capPct, namePct: b.namePct, sectorPct: b.sectorPct, endPct: b.endPct, ...own };
  l.capPct = capBeside(l.capPct, own?.cashPct);
  return endPct == null ? l : { ...l, endPct };
}
/** A limit of 100% is one that is off (a Custom rule may switch its end line off): never written as "100% below its peak". */
export const NO_END = "No fall from its peak ends this rule: that limit is off.";
const noStock = (pct: number) => (pct >= 100 ? "No limit for one stock" : `No stock above ${pct}%`);

/** The level card's lines (spec 2.3, "What you can change"). */
export function levelCardLines(level: Level, pot: number | null, endPct?: number | null, own?: OwnLimits) {
  const l = levelLimits(level, endPct, own);
  const money = pot !== null && Number.isFinite(pot) && pot > 0 ? ` (${aboutText(pot, l.capPct)})` : "";
  return {
    invested: `Up to ${l.capPct}% of the pot in stocks${money}`,
    caps: `${noStock(l.namePct)} · ${l.sectorPct >= 100 ? "no limit for a sector" : `no sector above ${l.sectorPct}%`}`,
    end: l.endPct >= 100 ? NO_END : `${NAME} ends this rule if the pot falls ${pct1(l.endPct)} below its peak.`,
  };
}

/** A level's two lines in the Change level sheet (spec 3). */
export function levelOptionLines(level: Level, pot: number | null, own?: OwnLimits): [string, string] {
  const l = levelLimits(level, null, own);
  const money = pot !== null && Number.isFinite(pot) && pot > 0 ? ` (${aboutText(pot, l.capPct)})` : "";
  return [`Up to ${l.capPct}% of the pot in stocks${money}.`, `${noStock(l.namePct)}. ${l.endPct >= 100 ? NO_END : `Ends the rule at ${l.endPct}% below the peak.`}`];
}
export const levelName = (l: Level) => LEVELS[l].name;

/** Spec 3: "The pot is 3.2% below its peak. At Steady the rule would end at 13%." Only when the new level's line is
 *  closer than twice the current fall. When the pot is already past the new line, the engine ends the rule in the
 *  next session and sells every stock (#1353 section 1, engine/book_risk.py _book_end): the sheet says so in red. */
export function endLineNote(fallPct: number | null, level: Level, own?: OwnLimits): string | null {
  if (fallPct === null || !(fallPct > 0)) return null;
  const end = levelLimits(level, null, own).endPct;
  if (endsRule(fallPct, level, own)) return `The pot is ${pct1(fallPct)} below its peak: at ${levelName(level)} ${NAME} ends this rule in the next session and sells every stock.`;
  if (end >= 2 * fallPct || end >= 100) return null;
  return `The pot is ${pct1(fallPct)} below its peak. At ${levelName(level)} the rule would end at ${end}%.`;
}

/** The new level's end line is already passed: choosing it ends the rule (the sheet's confirm turns destructive). */
export const endsRule = (fallPct: number | null, level: Level, own?: OwnLimits): boolean =>
  fallPct !== null && fallPct > 0 && fallPct >= levelLimits(level, null, own).endPct;

/** What a level change does to the stocks already held, from Backend's answer on #1353 (engine code at 9dcb0eb:
 *  risk/portfolio.py, strategies/momentum.py resize weeks). Lowering never forces a sale by itself. */
export function holdingsEffect(from: Level, to: Level): string {
  if (from === to) return `${NAME} keeps the stocks it holds and sells them only as the rule says.`;
  const lower = LEVEL_ORDER.indexOf(to) < LEVEL_ORDER.indexOf(from);
  return lower
    ? `${NAME} keeps the stocks it holds and sells them only as the rule says. It buys nothing new while the stocks are above the new limit for money in stocks. A stock above the new per-stock limit is cut to it at the next resize week (every second Wednesday).`
    : `${NAME} keeps the stocks it holds. It has more room for buys from the next weekly orders; a held stock is sized up only at a resize week (every second Wednesday).`;
}
/** The same for a Custom rule, which has its own days and limits. */
export const OWN_EFFECT = `${NAME} keeps the stocks it holds and sells them only as the rule says. The level changes only the limits that this rule does not set itself.`;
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
  // a day the calendar covers counts only if it lists it; before the calendar's first day, NYSE days
  const closed = (x: string) => !isTradingDay(x) || (x >= sessions[0] && !sessions.includes(x));
  // the first session of a week on Wednesday or later is the fill day; a later one the same week is not, also when the
  // first is past and no longer in the list (W10-3: Thursday 24 Dec 2026, after the orders of Wednesday)
  const fills = (d: string) => { for (let x = addDays(monday(d), 2); x < d; x = addDays(x, 1)) if (!closed(x)) return false; return wd(d) >= 3; };
  for (const d of sessions) {
    if (!open(d) || !fills(d)) continue;
    return { decide: sessionBefore(d, sessions), send: d };
  }
  return null;
}
/** The same from the engine's own report where it names the day (`next_fill`; what is decided and still to be sent comes
 *  first). `standard`: the rule is the one `nextWeekly` describes, so an older engine's silence leaves the date known.
 *  A day that is past (an old report) is no next one. */
export function nextOrders(now: number, sessions: string[], multiDay: unknown, standard: boolean): { decide: string; send: string } | null {
  const row = Object.values(obj(obj(multiDay)?.rules) ?? {}).map(obj).find((r) => r && r.retired !== true), told = date(row?.next_fill), st = obj(row?.standing), due = str(st?.state) === "due" ? date(st?.fill_session) : null;
  const et = etAt(now), send = told && [due, told].find((d) => d && (d > et.day || (d === et.day && et.min < sendUntilMin(d))));
  return send ? { decide: sessionBefore(send, sessions), send } : standard ? nextWeekly(now, sessions) : null;
}
/** While the engine is down: what comes first when it is back. Orders already decided go out late; only when the next decision's day is over
 *  as well is that one taken instead (R36-APP-1). */
export function backWord(next: { decide: string; send: string }, now: number, multiDay: unknown): string {
  const rows = Object.values(obj(obj(multiDay)?.rules) ?? {}).map(obj).filter((r) => r && r.retired !== true), row = rows.find((r) => str(obj(r?.standing)?.state) === "due") ?? rows[0], st = obj(row?.standing);
  const fill = str(st?.state) === "due" ? st?.fill_session : null, told = date(row?.next_fill), et = etAt(now);
  // `next` is past the decision after the reported one: that one was missed. The engine makes up the latest it missed, at most some days back
  if (told && next.send > told) return `When ${NAME} is back: a decision it missed comes first, if it is not too old.`;
  const over = et.day > next.decide || (et.day === next.decide && et.min >= closeMin(next.decide));
  return `When ${NAME} is back: ${fill && (date(fill) === next.send || !over) ? "any orders already decided go out" : `next decision ${dateWord(next.decide)}`}.`;
}
/** Beside the decision's day: after that day's close it is taken once its orders are due, and waits for the prices until then. */
export function decideWord(next: { decide: string; send: string }, now: number, multiDay: unknown): string {
  const due = Object.values(obj(obj(multiDay)?.rules) ?? {}).some((r) => { const st = obj(obj(r)?.standing); return str(st?.state) === "due" && date(st?.fill_session) === next.send; });
  const et = etAt(now), past = et.day > next.decide || (et.day === next.decide && et.min >= closeMin(next.decide));
  return due ? `${NAME} decided` : past ? `${NAME} decides once the prices are in` : `${NAME} decides`;
}
/** The "Next" sentence that only repeats those two days. */
export const SAYS_DAY = /^Next: (weekly orders|monthly orders|quarterly orders|orders every two weeks)/;

/** "21:50 (15:50 ET)" for the send window's start on day `d`. */
export const sendClock = (d: string, zone?: string) => clock(new Date(etInstant(d, sendFromMin(d))), zone);

// ---------------------------------------------------------------- the receipt (spec 3.2)

export type ReceiptStep = "sent" | "applied" | "offline" | "not_applied";
/** W6-12 (#1598): how long after the engine took the command off its queue the page waits for the run's levels to show
 *  it, before it says the change was not applied (the engine refused it). */
export const NOT_APPLIED_AFTER_MS = 60_000;
export function receiptText(step: ReceiptStep, at: string, scheduled: string | null): string {
  if (step === "applied") return `Done at ${at}.${scheduled ? ` ${scheduled}.` : ""}`;
  if (step === "not_applied") return `Sent at ${at}, but the run is not at that level: ${NAME} refused it, or another change came after it. The level shown here counts. Choose again if you want another.`;
  if (step === "offline") return `Sent at ${at}. ${NAME} is not running; it picks this up when it is back.`;
  return `Sent at ${at}. Waiting for ${NAME} to pick it up.`;
}
/** Under the level when this page has lost sight of the engine: `text` is the header chip's (lib/shellstate). */
export const lostLine = (text: string) => text === "State unknown" ? `A change can't be sent now: ${NAME}'s database answers with an error.` : "Connection lost: a change can't be sent until it is back.";
/** "Hunter today · Balanced from Mon 14 Dec" */
export const scheduledText = (current: Level, next: { level: Level; from_session: string }) =>
  `${levelName(current)} today · ${levelName(next.level)} from ${dateWord(next.from_session)}`;
