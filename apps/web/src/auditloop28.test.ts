// R28-APP-1: a held stock whose ticker changes is not a sale (migration 0132). The answers are the database's own over the real
// engine's rows (tests/test_audit_loop_28_0132_sql.py checks that they still are): B bought on 3 Aug, BN from 4 Aug, sold on 5 Aug.
import { describe, expect, it } from "vitest";
import { parseBook } from "./lib/book";
import { parseSold } from "./lib/multiday";
import { groupOrders } from "./lib/orders";
import { contributions, type OrderRow, ordersOf } from "./lib/results";
import answers from "./testkit.auditloop28.answers.json";

type Side = keyof typeof answers;
const added = (of: Side, from?: string) => {
  const a = answers[of], sold = parseSold(a.closed).filter((x) => !from || x.closed >= from), orders = ordersOf(a.orders as OrderRow[], sold).filter((o) => !from || o.session >= from);
  return Object.fromEntries(contributions(from ? parseBook(a.start) : null, parseBook(a.book), orders, sold).map((c) => [c.symbol, c.usd]));
};

describe("R28-APP-1: a new ticker is no sale", () => {
  it("what helped and what hurt has one stock, with what it really added", () => {
    expect(Math.min(...Object.values(added("old")))).toBeLessThan(-2_000); // the fault: B lost everything, BN came from nothing
    expect(added("new")).toEqual({ BN: 28.47, C: 20.87 });
    expect(added("new", "2026-08-04")).toEqual({ BN: 29.72, C: 19.69 }); // a week or a month that starts while it was B
  });
  it("Activity finds the result of a part sold under the old name", () => {
    const sale = (d: string, symbol: string, coid: string | null) => ({ kind: "fill", ts: `${d}T20:51:07Z`, filled_at: `${d}T20:50:00Z`, side: "sell", qty: 1, venue_px: 230, shadow_px: null, fees: null, tag: null, symbol,
      strategy: "trend_momentum", trade_id: null, exit_reason: "rank", pnl_usd: null, source: "multi_day", coid }) as never;
    const sold = parseSold([{ rule: "trend_momentum", symbol: "BN", opened_session: "2026-11-18", closed_session: "2026-12-10", qty: 2, avg_cost: 230, exit_px: 229.17, pnl_usd: -1.66, dividends: 0, days_held: 22, reason: "rank",
      sales: [{ coid: "x-B-1", session: "2026-12-08", qty: 1, pnl_usd: -3.43 }, { coid: "x-BN-1", session: "2026-12-10", qty: 1, pnl_usd: 1.77 }] }]);
    expect(groupOrders([sale("2026-12-08", "B", "x-B-1"), sale("2026-12-10", "BN", "x-BN-1")], sold).map((o) => [o.symbol, o.pnl])).toEqual([["BN", 1.77], ["B", -3.43]]);
    // another company's sale under the old name, or one without an order id, takes nobody's result
    expect(groupOrders([sale("2026-12-08", "B", "other"), sale("2026-12-08", "B", null)], sold).map((o) => o.pnl)).toEqual([null, null]);
  });
});
