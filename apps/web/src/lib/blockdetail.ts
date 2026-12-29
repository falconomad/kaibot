// The sentence or two behind a block's short words (lib/entryblock.ts), for the header's tooltip, Safety and the phones' sheets.
// Apart from it, since the short words are in the first load and nobody reads these before a tap.
import { NAME } from "../brand/brand";
import { type BlockCode, type EngineBlock, PRICE, UNREAD } from "./entryblock";

const MORE: Partial<Record<BlockCode | "unknown", string>> = {
  account_unread: `${NAME} could not read the paper account, so it buys nothing until it can. It tries again every minute. Sales still go out.`,
  session_start_incomplete: `${NAME} could not finish the start of its day, so it buys nothing until it has. It tries again every minute. Sales still go out.`,
  config_refused: "The engine could not use your strategy settings, so it buys nothing new this session. Sales still go out.",
  data_check: "New buys are blocked until the daily prices pass their check again. Sales still go out. The block ends by itself once the prices are right.",
  market_filter_off: "The market was weak at the last check (most often: SPY was below its 200-day average), so for now the rule buys nothing new, and buys left over from the last plan wait. It is checked again before the rule buys again. Sales still go out.",
  positions_unread: "The engine could not read what the broker holds, so it buys nothing until it can. Sales still go out.",
  account_restricted: `${NAME} buys nothing while Alpaca restricts the paper account, and Alpaca may refuse sales too. Sign in at Alpaca, open the paper account and see why. ${NAME} looks again before it next sends orders.`,
  shorting_on: `${NAME} buys nothing while the paper account allows selling short. Sales still go out. To switch it off, run ./scripts/alpaca_no_shorting.sh on the Mac. ${NAME} looks again before it next sends orders.`,
  rule_pause: "The rule that you made stops buying by its own limit, and buys again by itself. Sales still go out.",
  unknown: "The engine blocks new buys and gave a reason this page has no words for. Sales still go out. Safety has the log, under Technical details.",
};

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
const BOOKS_UNREAD_MORE = `${NAME} could not read the broker's account to compare its books, so it buys nothing until it can. It tries again every 15 minutes. Sales still go out.`;

/** One or two plain sentences; null when the short words say it all. */
export function blockDetail(b: EngineBlock): string | null {
  if (b.code === null || b.check === PRICE) return null;
  if (b.check === UNREAD) return BOOKS_UNREAD_MORE;
  const more = MORE[b.code] ?? null;
  return b.code === "data_check" && b.check ? `The check that failed: ${CHECKS[b.check]}. ${more}` : more;
}
/** The same for a trading state (lib/tradingstate.ts); null when no block is behind it. */
export const stateDetail = (s: { block?: EngineBlock } | null | undefined) => (s?.block ? blockDetail(s.block) : null);
