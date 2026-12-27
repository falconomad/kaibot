// Round 23, R23-APP-1: the evening before the send of Wed 30 Dec 2026, for both apps' tests.
export const EVENING = "2026-12-30T03:10:00Z";
export const PLAN23 = (over: object = {}) => ({ rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-12-29", fills_at_close_of: "2026-12-30", decided_at: "2026-12-30T02:56:12Z", decides: true,
  sell: [{ symbol: "PFE", why: "rank" }], buy_candidates: ["NEE", "XOM"], orders: [], note: "sized at 09:00 ET on the fill session", ...over }] });
/** The engine's check-in of that evening: the decision waits for its send. */
export const DUE = { state: "market_closed", lease: "held", trading_state: "active", entry_block: null, multi_day: { book: "running", rules: { trend_momentum: { rhythm: "weekly", next_fill: "2027-01-06", last_decision: "2026-12-29", standing: { state: "due", fill_session: "2026-12-30" } } } } };
const BUYS = /may buy|buy up to|NEE|go out|adjust/i;
/** [what, the run's status, the commands that wait, the row, what its sheet says, what neither says] */
export const SAID: [string, string, string[], string, string, RegExp | null][] = [
  ["nothing asked", "running", [], "sell PFE · may buy NEE, XOM · orders at the close of Wed 30 Dec", "May buy, best first, as far as places and cash allow: NEE, XOM.", null],
  ["Sell everything waits", "running", ["flatten_and_stop"], "everything is to be sold, as you asked · no buys", "You asked kaibo to sell everything. While that waits, this run buys nothing.", BUYS],
  ["New run waits", "running", ["pause", "new_run"], "everything is to be sold, for the new run · no buys", "You asked for a new run: kaibo is to sell everything first. While that waits, this run buys nothing.", BUYS],
  ["Sell everything waits, on a paused run", "paused", ["flatten_and_stop"], "everything is to be sold, as you asked · no buys", "While that waits, this run buys nothing.", BUYS],
  ["the run has ended", "stopped", [], "the run has ended · no buys", "The run has ended: nothing of this decision is sent.", BUYS],
  ["the run is paused", "paused", [], "sell PFE · no buys while the run is paused · orders at the close of Wed 30 Dec", "No buy goes out until you resume. Then it may buy, best first, as far as places and cash allow: NEE, XOM.", null],
];
