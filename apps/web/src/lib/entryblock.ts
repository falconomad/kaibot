// What the engine itself says about buying (third audit, W-3, 28 Nov 2026): the heartbeat's `trading_state`,
// `entry_block` and `entry_block_why` (#446: engine/core.py trading_detail, engine/state.py BLOCK_CODES), in plain words.
// Pure: unit-tested in entryblock.test.ts. Read by the trading-state line (lib/tradingstate.ts) and Home's "Next" line
// (lib/nextaction.ts), so the two never say different things about the same block.
//
// The heartbeat, on every beat:
// - `trading_state`: "active" | "reducing_only" (no buy; sales, stops and cancels go) | "halted" (cancels only);
// - `entry_block`: a short code, or null when nothing blocks. The KEY is absent when the engine could not read it
//   (trading_detail leaves an unreadable part out): absent is "not reported", never "nothing blocks";
// - `entry_block_why`: the engine's own words for the block. They are engine text ("data check
//   benchmark_bar_missing SPY: ...") and are never shown as they are: a code no screen may print (the audit found
//   "buys on hold, data_check" on Home). Only the data check's sub-code is read from them.
// An older shape is still read (a text, a list of texts or of {code, text}; `trading_state` as {state, why}): nothing
// in it is printed either, it only says that buys are blocked.
import { NAME } from "../brand/brand";
import { booksUnread } from "./accountread";

export type EngineTrading = "active" | "reducing_only" | "halted";

export interface EngineBlock {
  /** the engine's trading state; null when the heartbeat does not carry one this page knows */
  state: EngineTrading | null;
  /** the heartbeat carries `entry_block` (null there means: nothing blocks new buys) */
  reported: boolean;
  /** the block's code; "unknown" for a block whose code this page has no words for; null when nothing blocks */
  code: BlockCode | "unknown" | null;
  /** the data check that failed (ingest/entry_checks.py REASONS), when `code` is "data_check" and the words name it; PRICE for `positions_unread` when a price is meant; UNREAD for `reconcile_difference` when the broker could not be read; for `rule_pause` its limit in words */
  check: string | null;
}

const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const str = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);

/** engine/state.py BLOCK_CODES, each with the reason in plain words (it follows "Selling only — " or "buys on hold: ")
 *  and, where one line is not enough, a sentence for the tooltip and the Engine page. No word here is an engine code. */
const WORDS = {
  // Short, the telling word first: on a 1280 px screen the top bar cuts a long reason off (the tooltip has it whole).
  no_run: ["no run to trade"],
  run_not_running: ["the run is not running"],
  paused: ["the run is paused"],
  command_selling: ["selling everything, as asked"],
  account_not_clean: [`account holds positions or orders ${NAME} didn't place`],
  reconcile_difference: ["books and broker disagree"],
  // R15-APP-1: not in BLOCK_CODES, but engine/core.py gives them; both are tried again every minute, with nothing to do
  account_unread: ["the paper account can't be read", `${NAME} could not read the paper account, so it buys nothing until it can. It tries again every minute. Sales still go out.`],
  session_start_incomplete: ["the start of the day isn't finished", `${NAME} could not finish the start of its day, so it buys nothing until it has. It tries again every minute. Sales still go out.`],
  halted: ["a safety halt is in force"],
  lease_unverified: ["engine lease not verified"],
  clock_skew: ["the engine's clock and the broker's disagree"],
  daily_stop: ["daily stop reached"],
  config_refused: ["strategy settings refused", "The engine could not use your strategy settings, so it buys nothing new this session. Sales still go out."],
  data_check: ["daily prices failed a check", "New buys are blocked until the daily prices pass their check again. Sales still go out. The block ends by itself once the prices are right."],
  market_filter_off: ["market filter off", "The market filter is off, so the buys carried over from the last plan wait. Nothing else is blocked."],
  positions_unread: ["can't read the broker's positions", "The engine could not read what the broker holds, so it buys nothing until it can. Sales still go out."],
  // R15-APP-3, R15-APP-4: engine/state.py REPORTED_HOLDS, given only when nothing above is in force (trading_state stays active)
  account_restricted: ["Alpaca restricts the paper account", `${NAME} buys nothing while Alpaca restricts the paper account, and Alpaca may refuse sales too. Sign in at Alpaca, open the paper account and see why. ${NAME} looks again before it next sends orders.`],
  shorting_on: ["shorting is on in the paper account", `${NAME} buys nothing while the paper account allows selling short. Sales still go out. To switch it off, run ./scripts/alpaca_no_shorting.sh on the Mac. ${NAME} looks again before it next sends orders.`],
  rule_pause: ["your rule paused buying", "The rule that you made stops buying by its own limit, and buys again by itself. Sales still go out."],
  unknown: ["buys blocked, reason not known here", "The engine blocks new buys and gave a reason this page has no words for. Sales still go out. Safety has the log, under Technical details."],
} as const satisfies Record<string, readonly [string] | readonly [string, string]>;
export type BlockCode = Exclude<keyof typeof WORDS, "unknown">;
/** Codes that the engine gives beside its BLOCK_CODES. */
const BESIDE = ["account_unread", "session_start_incomplete", "account_restricted", "shorting_on", "rule_pause"];
export const BLOCK_CODES = Object.keys(WORDS).filter((c) => c !== "unknown" && !BESIDE.includes(c)) as BlockCode[];

/** The daily-data checks (ingest/entry_checks.py REASONS), each as a plain clause. */
const CHECKS: Record<string, string> = {
  benchmark_bar_missing: "SPY's daily price for the last session has not arrived",
  daily_bar_stale: "a stock's daily prices end before SPY's",
  price_not_positive: "a daily price is zero or missing",
  split_not_applied: "a price step the size of a split has no split recorded",
  universe_stale: "the list of S&P 500 members has not been updated",
  universe_incomplete: "too many S&P 500 members have no daily prices in the store",
  price_jump: "a price moved far out of its usual range",
  checks_failed: "the checks themselves could not run",
};
const CHECK_PREFIX = "data check ";
/** R14-APP-1: the engine gives `positions_unread` also when a holding has no fresh price, or its split is not booked yet
 *  (engine/bookkeeping.py `_md_blind_check`); its words say which. */
const PRICE = "price";
/** R15-APP-1: `reconcile_difference` is also given when the broker could not be read for the comparison. */
const UNREAD = "unread";
/** R15-APP-4: the rule's own numbers (engine/owner_limits.py pause_words): "week loss: 1% or more, no buys for the rest of the week",
 *  "losing sales: 3 in a row, no buys for 5 sessions". Null for words without them: then the limit is not named. */
function pauseLimit(why: string): string | null {
  const loss = /^(week|month) loss\b\D*(\d+(?:\.\d+)?)%/.exec(why), row = /^losing sales\b\D*(\d+)/.exec(why);
  return loss ? `the pot fell ${loss[2]}% or more this ${loss[1]}` : row ? `${row[1]} losing sales in a row` : null;
}

const isCode = (c: string): c is BlockCode => c !== "unknown" && Object.prototype.hasOwnProperty.call(WORDS, c);

/** The engine's own report in the heartbeat's `detail`. */
export function engineBlock(detail: unknown): EngineBlock {
  const d = obj(detail) ?? {};
  const t = d.trading_state;
  const s = typeof t === "string" ? t : str(obj(t)?.state);
  const state = s === "active" || s === "reducing_only" || s === "halted" ? s : null;
  const reported = Object.prototype.hasOwnProperty.call(d, "entry_block");
  const raw = Array.isArray(d.entry_block) ? d.entry_block[0] : d.entry_block;
  const first = str(raw) ?? str(obj(raw)?.code) ?? str(obj(raw)?.text);
  const why = str(d.entry_block_why) ?? str(obj(raw)?.text) ?? first ?? "";
  // a block is there when the engine names one, or when it says "reducing only" or "halted" without naming it
  const blocked = first !== null || state === "reducing_only" || state === "halted";
  const code = !blocked ? null : first !== null && isCode(first) ? first : why.startsWith(CHECK_PREFIX) ? "data_check" : "unknown";
  const sub = code === "data_check" && why.startsWith(CHECK_PREFIX) ? why.slice(CHECK_PREFIX.length).split(/[\s:]/, 1)[0] : "";
  return { state, reported, code, check: sub in CHECKS ? sub : code === "positions_unread" && /^(no fresh|the) price /.test(why) ? PRICE : code === "reconcile_difference" && booksUnread(d) ? UNREAD : code === "rule_pause" ? pauseLimit(why) : null };
}

const BOOKS_UNREAD = "the books are not compared with the broker yet";
const BOOKS_UNREAD_MORE = `${NAME} could not read the broker's account to compare its books, so it buys nothing until it can. It tries again every 15 minutes. Sales still go out.`;

/** The reason in a few plain words, or null when nothing blocks. Never an engine code. */
export function blockWords(b: EngineBlock): string | null {
  return b.code === null ? null : b.check === PRICE ? "a held stock's price or split is in doubt" : b.check === UNREAD ? BOOKS_UNREAD : `${WORDS[b.code][0]}${b.code === "rule_pause" && b.check ? `: ${b.check}` : ""}`;
}

/** One or two plain sentences for the tooltip and the Engine page; null when the short words say it all. */
export function blockDetail(b: EngineBlock): string | null {
  if (b.code === null || b.check === PRICE) return null;
  if (b.check === UNREAD) return BOOKS_UNREAD_MORE;
  const w: readonly string[] = WORDS[b.code];
  const more = w[1] ?? null;
  if (b.code === "data_check" && b.check) return `The check that failed: ${CHECKS[b.check]}. ${more}`;
  return more;
}
