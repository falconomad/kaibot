import { describe, expect, it } from "vitest";
import { cell, fillsCsv, monthWord, parseStatement, potCsv, statementCsv } from "./statement";

// kb_statement's answer (migration 0075) for a month with two fills and a dividend
const RAW = {
  run_id: 1, month: "2026-12", from: "2026-12-01", to: "2026-12-31", closed: true, months: ["2026-12", "2026-11"], sessions: 4,
  first: "2026-12-01", last: "2026-12-08", start_usd: 10050, end_usd: 10120, deposits_usd: 0, withdrawals_usd: 0, pnl_usd: 70,
  realized_usd: 12.5, dividends_usd: 3, held_change_usd: 54.5, fees_usd: 0.02, bought_usd: 1000, sold_usd: 512.5,
  spy_ret: 0.0406, same_spy_ret: 0.0032, same_spy_usd: 32.16, check: { reconciles: true, diff_usd: 0 }, breaks: [],
  cash_check: { start_usd: 9000, end_usd: 8515.48, expected_end_usd: 8515.48, diff_usd: 0 },
  fills: [
    { ts: "2026-12-02T20:50:00+00:00", filled_at: "2026-12-02T20:50:01Z", session: "2026-12-02", rule: "trend_momentum", symbol: "XOM",
      side: "sell", qty: 5, px: 102.5, value_usd: 512.5, fees_usd: 0.02, order_id: "c2", reason: "rank" },
    { ts: "2026-12-03T20:50:00+00:00", filled_at: null, session: "2026-12-03", rule: "trend_momentum", symbol: "=CMD",
      side: "buy", qty: 10, px: 100, value_usd: 1000, fees_usd: 0, order_id: "c3, x", reason: null },
    { session: "2026-12-03", symbol: "BAD", side: "short", qty: 1, px: 1 },
  ],
  corporate_actions: [{ ts: "2026-12-07T15:00:00Z", session: "2026-12-07", type: "dividend_booked", symbol: "XOM", detail: "3" }],
};

describe("parseStatement (#1290)", () => {
  it("reads the statement; start + flows + result = end", () => {
    const s = parseStatement(RAW)!;
    expect(s.fills.map((f) => f.symbol)).toEqual(["XOM", "=CMD"]);
    expect(s.startUsd! + s.depositsUsd - s.withdrawalsUsd + s.pnlUsd!).toBe(s.endUsd);
    expect([s.reconciles, s.diffUsd, s.cashDiffUsd, s.months]).toEqual([true, 0, 0, ["2026-12", "2026-11"]]);
    expect(s.corporate).toEqual([{ session: "2026-12-07", type: "dividend_booked", symbol: "XOM", detail: "3" }]);
  });
  it("not applied or nonsense: null", () => {
    expect(parseStatement(null)).toBeNull();
    expect(parseStatement({ month: "December" })).toBeNull();
  });
});

describe("the CSV files", () => {
  const s = parseStatement(RAW)!;
  it("fills: one row per fill, totals equal the statement, cells quoted and never a formula", () => {
    const lines = fillsCsv(s).trimEnd().split("\r\n");
    expect(lines[0]).toBe("session,time,symbol,side,shares,price,value_usd,costs_usd,rule,order_id,reason");
    expect(lines[1]).toBe("2026-12-02,2026-12-02T20:50:01Z,XOM,sell,5,102.5,512.5,0.02,trend_momentum,c2,rank");
    expect(lines[2]).toBe("2026-12-03,2026-12-03T20:50:00+00:00,'=CMD,buy,10,100,1000,0,trend_momentum,\"c3, x\",");
    expect(lines.slice(3)).toEqual(["total bought,,,buy,,,1000,,,,", "total sold,,,sell,,,512.5,,,,", "total costs,,,,,,,0.02,,,"]);
    expect(lines).toHaveLength(6);
  });
  it("the statement and the pot by day", () => {
    const st = statementCsv(s);
    expect(st).toContain("start value usd,10050\r\n");
    expect(st).toContain("end value usd,10120\r\n");
    expect(st).toContain("reconciles to the ledger,true\r\n");
    expect(st).toContain("corporate action 2026-12-07 XOM,dividend_booked: 3\r\n");
    expect(potCsv([{ session: "2026-12-01", closeEquity: 10040, marked: true }, { session: "2026-12-02", closeEquity: 1, marked: false }]))
      .toBe("session,pot_usd\r\n2026-12-01,10040\r\n");
  });
  it("cells", () => {
    expect([cell(null), cell(-3.5), cell("a\"b"), cell("@x"), cell("+1"), cell(true)]).toEqual(["", "-3.5", "\"a\"\"b\"", "'@x", "'+1", "true"]);
    expect(monthWord("2026-12")).toBe("December 2026");
  });
});
