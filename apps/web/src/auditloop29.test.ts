// R29-APP-1 and R29-APP-2: a held stock taken over for cash is a sale, and a spin-off moves a part of its parent's cost (migration
// 0132). The answers are the database's own over the real engine's rows (tests/test_audit_loop_28_0132_sql.py checks that they still are).
import { describe, expect, it } from "vitest";
import { parseBook } from "./lib/book";
import { parseSold, reasonText } from "./lib/multiday";
import { groupOrders } from "./lib/orders";
import { contributions, type OrderRow, ordersOf } from "./lib/results";
import { RUNS_WORDS } from "./lib/settingsview";
import { fillsCsv, parseStatement } from "./lib/statement";
import type { Fill } from "./lib/tapesales";
import answers from "./testkit.auditloop29.answers.json";

type Side = keyof typeof answers;
const sold = (of: Side) => parseSold(answers[of].closed);
const added = (of: Side, from?: string) => {
  const a = answers[of], closed = sold(of).filter((x) => !from || x.closed >= from), orders = ordersOf(a.orders as OrderRow[], closed).filter((o) => !from || o.session >= from);
  return Object.fromEntries(contributions(from ? parseBook(a.start) : null, parseBook(a.book), orders, closed).map((c) => [c.symbol, [c.usd, Math.round(c.pct! * 10) / 10, c.state]]));
};
const pot = (of: Side, from?: string) => { const a = answers[of]; return a.book.mtm.equity_reported - (from ? a.start.mtm.equity_reported : 50_000); };
const sum = (x: ReturnType<typeof added>) => Object.values(x).reduce((s, v) => s + (v[0] as number), 0);

describe("R29-APP-1: a stock taken over for cash", () => {
  it("is sold at the cash price in Results, from the start and in a week of its own, and the figures add up to the pot's change", () => {
    expect(added("taken")).toEqual({ B: [111.5, 4.9, "sold"], C: [20.87, 0.9, "open"] });
    expect(sum(added("taken"))).toBeCloseTo(pot("taken"), 0);
    expect(added("taken", "2026-08-04").B).toEqual([112.75, 5, "sold"]);
    expect(sum(added("taken", "2026-08-04"))).toBeCloseTo(pot("taken", "2026-08-04"), 0);
  });
  it("is a sale in Activity with its result and in words, and in the closed list", () => {
    const [sale] = groupOrders(answers.taken.tape.filter((x) => x.kind === "fill") as unknown as Fill[], sold("taken")).filter((o) => o.side === "sell");
    expect([sale.symbol, sale.qty, sale.avgPx, sale.pnl, sale.session]).toEqual(["B", 23, 102.96, 111.49, "2026-08-04"]);
    expect(reasonText(sale.why)).toBe("taken over for cash");
    expect(sold("taken").map((x) => [x.symbol, x.qty, x.pnl, reasonText(x.reason)])).toEqual([["B", 23, 111.49, "taken over for cash"]]);
  });
  it("is in the statement and in its CSV of fills, and no cash is left unexplained", () => {
    const s = parseStatement(answers.taken.statement)!;
    expect([s.soldUsd, s.realizedUsd, s.cashDiffUsd]).toEqual([2368.08, 111.5, 0]);
    expect(fillsCsv(s)).toContain("B,sell,23,102.96,2368.08,0,trend_momentum,,cash_merger");
    expect(s.corporate).toEqual([{ session: "2026-08-04", type: "cash_merger_booked", symbol: "B", detail: "102.96" }]);
  });
});

describe("R29-APP-2: a spin-off", () => {
  it("each stock's result is the one of Portfolio and of the closed list", () => {
    const b = parseBook(answers.spun.book).positions.find((p) => p.symbol === "B")!, cs = added("spun");
    expect(cs.B[0]).toBeCloseTo((b.mark - b.avgCost) * b.qty, 1);
    expect(sold("spun").map((x) => [x.symbol, x.pnl])).toEqual([["BW", -8.45]]);
    expect(cs.BW).toEqual([-8.45, -3.7, "sold"]);
    expect(sum(cs)).toBeCloseTo(pot("spun"), 0);
    expect(sum(added("spun", "2026-08-04"))).toBeCloseTo(pot("spun", "2026-08-04"), 0);
    expect(added("spun", "2026-08-04").BW).toEqual(cs.BW);
  });
  it("before 0132, and in a period that starts after it, nothing is moved", () => {
    const end = parseBook(answers.spun.book), at = (spinOffs: unknown) => contributions({ positions: [], spinOffs }, end, []).map((c) => c.usd);
    expect(at(answers.spun.book.spin_offs)).toEqual(contributions(null, { ...end, spinOffs: undefined }, []).map((c) => c.usd));
    for (const bad of [undefined, null, "x", {}, [null, 5, {}, { parent: "B", symbol: "BW", usd: "x" }, { parent: "B", symbol: "NOT HERE", usd: 5 }]])
      expect(contributions(null, { ...end, spinOffs: bad }, []).map((c) => c.usd)).toEqual(at(answers.spun.book.spin_offs));
  });
});

it("R29-APP-3: Settings promises no results of their own after a level change", () => {
  expect(RUNS_WORDS.change).toBe("A level change never applies mid-session: it applies from the next open. Pause buying or sell everything on");
});
