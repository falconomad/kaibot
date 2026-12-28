// What the dashboard may say about stop orders (third audit, W-2, 28 Nov 2026: "Every holding has a safety stop at the
// broker" was on eleven screens while every holding's stop state was `none_by_design` and the broker held no order).
// Pure: unit-tested in stopfacts.test.tsx.
//
// The rule: no screen states as a fixed sentence that a holding has, keeps or gets a stop order. Every such sentence is
// built here from what the page has read:
// - kb_book's positions: `stop` {price, state} and `stop_state` ("resting" | "re-arming" | "missing" |
//   "none_by_design"), with the heartbeat's exit kinds (lib/exits.exitOf, lib/book.bookChecks);
// - the heartbeat's `experiments[].retire_drawdown_pct`: the fall from its peak at which the whole book is sold.
// With no book read (loading, an error, a replay) the facts are unknown and the sentences say nothing about stops.
import { NAME } from "../brand/brand";
import { type Book, bookChecks } from "./book";
import { exitOf } from "./exits";
import { type Rhythm, obj, rhythmOf } from "./nextaction";

export interface StopFacts {
  /** false: the page has not read the book, so it says nothing about stops */
  known: boolean;
  /** the book was read, but this run's first close is not booked yet: its empty list is not "nothing held" */
  unbooked?: boolean;
  /** stocks held at the last booked close, and since, without those sold (lib/book.heldBook) */
  n: number; /** some were traded since */ now?: boolean;
  /** symbols whose stop order rests at the broker / is being placed again / should be there and is not */
  resting: string[]; rearming: string[]; missing: string[];
  /** symbols with no stop order by design: their rule sells by its list */
  byDesign: string[];
  /** how often the rules that sell by their list decide, when every one of them has the same rhythm */
  cadence: Rhythm | null;
  /** when nothing is held: how the running rules exit, when the heartbeat says and they agree */
  ruleExit: "target_list" | "broker_stop" | null;
  /** one of those rules also sells at a price of its own (a stop loss, a trailing stop, a take profit), judged after each close */
  prices?: boolean;
  /** the whole book is sold when it falls this far from its peak, in percent (null: not reported) */
  endPct: number | null;
}

export const UNKNOWN_STOPS: StopFacts = { known: false, n: 0, resting: [], rearming: [], missing: [], byDesign: [], cadence: null,
  ruleExit: null, endPct: null };

const base = (rule: string) => rule.split("~", 1)[0].trim();
const same = <T,>(xs: T[]): T | null => (xs.length && xs.every((x) => x === xs[0]) ? xs[0] : null);

/** `book`: kb_book, parsed (undefined or null: not read). `kinds`: the heartbeat's rule -> exit kind
 *  (lib/engineevents.exitKinds). `rules`: the rules the engine runs now (the heartbeat's multi_day rules, not retired).
 *  `endPct`: the heartbeat's experiment retire line (lib/experiment `retirePct`). `md`: the heartbeat's multi_day block. */
export function stopFacts(book: Book | null | undefined, kinds: Record<string, string> = {}, rules: string[] = [],
  endPct: number | null = null, md?: unknown): StopFacts {
  if (!book) return UNKNOWN_STOPS;
  const exits = rules.map((r) => kinds[r] ?? kinds[base(r)]).map((k) => (k === "target_list" ? "target_list" : k ? "broker_stop" : null));
  const end = endPct !== null && Number.isFinite(endPct) && endPct > 0 ? endPct : null;
  const row = (r: string) => { const all = obj(obj(md)?.rules); return obj(all?.[r]) ?? obj(all?.[base(r)]); };
  const own = (rs: string[]) => ({ cadence: same(rs.map((r) => rhythmOf(r, row(r)))), ...(rs.some((r) => row(r)?.price_exits === true) ? { prices: true } : {}) });
  // kb_book has no session until the run's first close (lib/startover holding): what it holds is not known, never "nothing"
  if (book.session === null)
    return { ...UNKNOWN_STOPS, unbooked: true, ...own(rules), ruleExit: same(exits), endPct: end };
  // R5-APP-1: a stock bought since the close counts where its rule keeps no stop order; for any other, and while orders are
  // under way with nothing held, the page does not know
  const more = book.now?.bought ?? [];
  if (more.some((p) => exitOf(p, kinds) !== "target_list") || (book.now?.open && !book.positions.length && !more.length)) return UNKNOWN_STOPS;
  if (more.length) book = { ...book, positions: [...book.positions, ...more] };
  const c = bookChecks(book, kinds);
  const off = new Set([...c.missing, ...c.rearming, ...c.byDesign]);
  const resting = book.positions.filter((p) => !off.has(p.symbol)).map((p) => p.symbol);
  const listRules = c.n ? book.positions.filter((p) => c.byDesign.includes(p.symbol)).map((p) => p.rule) : rules;
  return { known: true, ...(book.now ? { now: true } : {}), n: c.n, resting, rearming: c.rearming, missing: c.missing, byDesign: c.byDesign,
    ...own(listRules), ruleExit: same(exits),
    endPct: end };
}

export const stocks = (n: number) => `${n} stock${n === 1 ? "" : "s"}`;
const names = (s: string[], max = 6) => (s.length > max ? `${s.slice(0, max).join(", ")} and ${s.length - max} more` : s.join(", "));
export const pctText = (v: number) => `${Number.isInteger(v) ? v : Number(v.toFixed(1))}%`;
/** "at its weekly decision" / "at its next decision", and at a price where the rule has one */
export const atDecision = (f: StopFacts) => `at its ${f.cadence === "two_weeks" ? "decision every two weeks" : `${f.cadence ?? "next"} decision`}${f.prices ? ", or at a price of its own, which it checks after each close" : ""}`;
/** The stocks the book holds; null while it has not been read. */
export const heldNames = (f: StopFacts) => (f.known ? [...f.resting, ...f.rearming, ...f.missing, ...f.byDesign] : null);
/** A stop order is at the broker (or being placed again) for at least one holding. */
export const anyStop = (f: StopFacts) => f.known && f.resting.length + f.rearming.length > 0;
/** Every holding is without a stop order by design. */
export const allByDesign = (f: StopFacts) => f.known && f.n > 0 && f.byDesign.length === f.n;

/** One sentence for a sheet: what the stocks held have at the broker. "" when the page does not know.
 *  `who`: the sentence's subject where the text before it has not named the app ("kaibo keeps no stop order ..."). */
export function holdingsLine(f: StopFacts, who?: string): string {
  if (!f.known) return "";
  const It = who ?? "It", it = who ?? "it";
  if (f.n === 0) return f.now ? `${It} holds no stocks now.` : `${It} held no stocks at the last close.`;
  const one = f.n === 1;
  // "keeps no stop order": what the book's stop state says (none by design). It is not "no order exists": while the
  // engine is silent the fail-safes may have put an emergency stop there (FAILSAFE_TEXT), which the book does not show.
  if (allByDesign(f))
    return `${It} keeps no stop order at the broker for the ${stocks(f.n)} it holds: the rule sells ${one ? "it" : "them"} by its list, ${atDecision(f)}.`;
  if (f.resting.length === f.n) return one ? `The stock ${it} holds has a stop order at the broker.` : `Each of the ${f.n} stocks ${it} holds has a stop order at the broker.`;
  const parts = [
    f.resting.length ? `${f.resting.length} ${f.resting.length === 1 ? "has" : "have"} a stop order at the broker (${names(f.resting)})` : "",
    f.byDesign.length ? `${f.byDesign.length} ${f.byDesign.length === 1 ? "has" : "have"} none because ${f.byDesign.length === 1 ? "its" : "their"} rule sells by its list${f.prices ? " or at a price it checks after each close" : ""} (${names(f.byDesign)})` : "",
    f.rearming.length ? `${f.rearming.length} ${f.rearming.length === 1 ? "has" : "have"} one being placed again (${names(f.rearming)})` : "",
    f.missing.length ? `${f.missing.length} should have one and ${f.missing.length === 1 ? "has" : "have"} none (${names(f.missing)})` : "",
  ].filter(Boolean);
  return `Of the ${stocks(f.n)} ${it} holds, ${parts.join("; ")}.`;
}

/** "Sales go on as usual." and, only when a stop order is at the broker, that it stays there. */
export function salesLine(f: StopFacts): string {
  return anyStop(f) ? "Sales go on as usual, and the stop orders at the broker stay in place." : "Sales go on as usual.";
}

/** " and keeps the stop orders that are at the broker" for a sentence about what a halt leaves alone; "" when none is. */
export const keepsStops = (f: StopFacts) => (anyStop(f) ? " and keeps the stop orders that are at the broker" : "");

/** A day position's bracket orders (its sheet, beside their prices). */
export const DAY_STOPS = `${NAME} manages each trade itself; the stop and target rest at the broker.`;
export const HOLDING_STOP = "Safety stop at the broker";
