// Audit loop, round 50 (R50-WEB-1): a week without buys because the market is weak says so, from kb_multiday_plan's `limits` (0137).
// The database's own answers: tests/test_audit_loop_50_0137_sql.py.
// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { planView, sheetOf } from "./lib/activityview";
import { blockDetail } from "./lib/blockdetail";
import { engineBlock } from "./lib/entryblock";
import { type Plan, parsePlan } from "./lib/multiday";
import { leftOut, mayBuy } from "./lib/planwords";

const WEAK = [{ why: "weak", symbols: [] }];
const plan = (over: object = {}): Plan => parsePlan({ rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-12-15", fills_at_close_of: "2026-12-16", decides: true, sell: [], buy_candidates: [], orders: [], limits: WEAK, ...over }] })[0];
const evening = new Date("2026-12-15T22:00:00Z"), after = new Date("2026-12-16T22:00:00Z");
const sheet = (p: Plan, now: Date) => sheetOf({ kind: "plan", ts: "2026-12-15T21:10:00Z", p } as never, now).text.map((x) => x.t).join(" ");

describe("R50-WEB-1: a weak market", () => {
  it("with sales in the evening: no buys, and why", () => {
    const p = plan({ sell: [{ symbol: "AMZN", why: "rank" }], note: "sized at 09:00" });
    expect(planView(p).line).toBe("sell AMZN · no buys: the market is weak · orders at the close of Wed 16 Dec");
    expect(mayBuy(p).names).toEqual([]);
    expect(sheet(p, evening)).toContain("The market is weak: the rule buys nothing new.");
  });
  it("R51-WEB-1: without a sale by the list the row still says that sizes may be adjusted", () => {
    expect(planView({ ...plan(), sized: false }).line).toBe("nothing to sell · no buys: the market is weak · sizes may be adjusted at the close of Wed 16 Dec");
  });
  it("R70-PHONE-1: a rule with 'Hold half' sells half of every stock: never 'nothing to sell'", () => {
    const text = "The market is weak: your rule holds every stock at half its size and buys nothing new", limits = [{ why: "rule", symbols: [], text }];
    const p = plan({ limits, note: "sized at 09:00" }), sale = plan({ limits, note: "sized at 09:00", sell: [{ symbol: "AMZN", why: "rank" }] });
    expect(planView(p).line).toBe("the market is weak: your rule holds every stock at half its size and buys nothing new · sizes may be adjusted at the close of Wed 16 Dec");
    expect(planView(sale).line).toBe("sell AMZN · no buys: the market is weak: your rule holds every stock at half its size and buys nothing new · orders at the close of Wed 16 Dec");
    expect(sheet(p, evening)).toContain(`${text}.`);
  });
  it("after the orders, with and without a sale", () => {
    const none = plan(), sold = plan({ sell: [{ symbol: "AMZN", why: "rank" }], orders: [{ symbol: "AMZN", action: "sell", shares_now: 3, shares_target: 0, state: "filled", filled_qty: 3 }] });
    expect(planView(none).line).toBe("no orders at the close of Wed 16 Dec · the market was weak");
    expect(sheet(none, after)).toMatch(/it had no orders at the close of Wed 16 Dec\. The market was weak: the rule bought nothing new\./);
    expect(planView(sold).line).toMatch(/^sell AMZN · buy none · .* · the market was weak$/);
    expect(leftOut(sold)!.text).toEqual(["The market was weak: the rule bought nothing new."]);
  });
  it("without the reason nothing changes; another reason still needs its stocks", () => {
    expect(planView(plan({ limits: [] })).line).toBe("no orders at the close of Wed 16 Dec");
    expect(plan({ limits: [{ why: "cash", symbols: [] }] }).limits).toBeUndefined();
  });
  it("the words behind 'market filter off' do not say that nothing else is blocked", () => {
    const t = blockDetail(engineBlock({ trading_state: "active", entry_block: "market_filter_off", entry_block_why: "market filter off" }));
    expect(t).toMatch(/buys nothing new/); expect(t).not.toMatch(/Nothing else is blocked/);
  });
});
