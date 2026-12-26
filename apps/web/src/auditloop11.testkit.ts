// R11-APP-1: the order day of Wed 16 Dec as the engine wrote it on SimBroker: XOM filled 2 of 5, NEE wholly, and the sale of GOOGL 1 of 2; the
// answers of kb_multiday_plan, kb_book and kb_health, cut to those stocks. Read by both apps' tests (auditloop11).
type Step = "sent" | "closed" | "next";
/** `older`: a database before 0124, which says only "filled". */
export function partWeek(step: Step, older = false) {
  const over = step !== "sent", rule = "trend_momentum", order = (symbol: string, action: string, shares_now: number, shares_target: number, filled_qty: number) =>
    ({ symbol, action, shares_now, shares_target, why: action === "sell" ? "rank" : 5, state: "filled", coid: `kb3-${rule}-${symbol}-20261216-${action}-1`, ...(older ? {} : { held: null, filled_qty }) });
  const gone = (symbol: string, side: string, qty: number, filled: number) => ({ ts: "2026-12-16T21:00:07Z", type: "multi_day_unfilled", run_id: 7, payload: { strategy: rule, symbol, side, qty, filled, left: qty - filled, session: "2026-12-16", status: "expired" } });
  const held = (symbol: string, qty: number) => ({ rule, symbol, qty, avg_cost: 90, mark: 91, last: 91, opened_session: "2026-12-09", dividends: 0, stop: null, exit: "target_list" });
  const plan = { rules: [{ rule, decided_after_close_of: "2026-12-15", decided_at: "2026-12-15T21:00:07+00:00", fills_at_close_of: "2026-12-16", decides: true, sell: [{ symbol: "GOOGL", why: "rank" }], buy_candidates: ["XOM", "NEE"], skipped: 0, note: null,
    orders: [order("GOOGL", "sell", 2, 0, 1), order("NEE", "buy", 0, 5, 5), order("XOM", "buy", 0, 5, 2)], ...(older ? {} : { last: { session: "2026-12-16", sent: { XOM: "accepted", NEE: "accepted" }, held: {}, bought: { XOM: 2, NEE: 5 } } }) }] };
  const book = { run_id: 7, session: over ? "2026-12-16" : "2026-12-15", mtm: { ts: over ? "2026-12-16T21:00:07Z" : "2026-12-15T21:00:07Z", at_close: true, cash: 9000, invested: 1000, equity: 10_000, equity_reported: 10_000, start_equity: 10_000 },
    positions: over ? [held("GOOGL", 1), held("NEE", 5), held("XOM", 2)] : [held("GOOGL", 2)], exposure: { gross: 0.1, by_rule: [] }, reconciled: { ok: true, ts: "2026-12-16T21:06:00Z", positions: {}, cash_diff: 0 } };
  const fill = (symbol: string, side: string, qty: number) => ({ kind: "fill", ts: "2026-12-16T20:51:07Z", filled_at: "2026-12-16T20:50:00Z", symbol, side, qty, venue_px: 91, strategy: rule, trade_id: null, shadow_px: null, fees: null, exit_reason: side === "sell" ? "rank" : null, pnl_usd: null, source: "multi_day", coid: `kb3-${rule}-${symbol}-20261216-${side}-1` });
  return { now: step === "sent" ? "2026-12-16T20:52:00Z" : step === "closed" ? "2026-12-16T21:03:00Z" : "2026-12-17T16:00:00Z", plan, book,
    events: over ? [gone("XOM", "buy", 5, 2), gone("GOOGL", "sell", 2, 1)] : [], tape: [fill("GOOGL", "sell", 1), fill("NEE", "buy", 5), fill("XOM", "buy", 2)] };
}
/** The rows of "At the close of Wed 16 Dec", as [stock, its line, its state], at 15:52, after the close, and after it on an older database. */
export const PART_SAID: [Step, boolean, [string, string, string][]][] = [
  ["sent", false, [["GOOGL", "Sell all 2 shares · fell out of the top ranks", "1 of 2 sold so far"], ["NEE", "Buy 5 shares · bought at the close of Wed 16 Dec", "filled"], ["XOM", "Buy 5 shares", "2 of 5 bought so far"]]],
  ["closed", false, [["GOOGL", "1 share not filled · expired at the close", "1 of 2 sold"], ["NEE", "Buy 5 shares · bought at the close of Wed 16 Dec", "filled"], ["XOM", "3 shares not filled · expired at the close", "2 of 5 bought"]]],
  ["closed", true, [["GOOGL", "1 share not filled · expired at the close", "1 of 2 sold"], ["NEE", "Buy 5 shares · bought at the close of Wed 16 Dec", "filled"], ["XOM", "3 shares not filled · expired at the close", "2 of 5 bought"]]],
];
