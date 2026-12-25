// R2-APP-1: the counts of the example against the engine's own rule. counts.fixture.json is made by that rule
// (tests/unit/test_builder_counts.py, which also fails when the two differ).
import { describe, expect, it } from "vitest";
import type { Settings } from "../custom/contract";
import { effective } from "../custom/model";
import { SECTOR_SYMBOLS } from "../custom/universe";
import counts from "./counts.fixture.json";
import { example, exampleFoot, exampleHead, most } from "./example";
import { band, checkRows } from "./pictures";
import { builderCaps } from "./testkit-builder";

const eff = (s: Settings) => effective(builderCaps(), s);
describe("how many stocks a rule would pick and could hold", () => {
  it.each(counts)("$stocks stocks, top $enter_top_pct%, keep $exit_top_pct%, at most $max_names: $pick and $hold", (r) => {
    const { enter_top_pct, exit_top_pct, max_names, new_names_max, min_hold_days } = r;
    expect(most(eff({ rule: "own_rule", enter_top_pct, exit_top_pct, max_names, new_names_max, min_hold_days, check_price_min: r.checks ? 10 : null }), r.stocks)).toEqual({ pick: r.pick, hold: r.hold });
    if (new_names_max === null && r.stocks * enter_top_pct / 100 <= max_names) expect(band(eff({ enter_top_pct }), r.stocks).say).toContain(` ${r.pick} of ${r.stocks} `);
  });
  it("one sector: a fifth of it, not the whole of it", () => {
    const e = eff({ universe: "sectors", universe_sectors: ["XLE"] }), n = Math.ceil(0.2 * SECTOR_SYMBOLS.XLE.length);
    expect(example(e, []).n).toBe(n); expect(example(e, []).symbols).toHaveLength(n); expect(example(e, [], true).n).toBe(n);
    expect(example(eff({ universe: "sectors", universe_sectors: ["XLE"], exit_top_pct: 50 }), [], true).n).toBe(Math.ceil(0.5 * SECTOR_SYMBOLS.XLE.length));
  });
  it("a list of 6: 2 stocks; the words say it is the most", () => {
    const x = example(eff({ universe: "list", universe_list_id: 4 }), [{ id: 4, name: "Mine", size: 6, symbols: ["AAPL", "MSFT", "NVDA", "JPM", "XOM", "GE"] }]);
    expect(x.n).toBe(2); expect(exampleHead("Could hold", x.n)).toBe("Could hold: up to 2 stocks"); expect(exampleHead("Could hold", 1)).toBe("Could hold: up to 1 stock"); expect(exampleFoot(20)).toMatch(/^First 14 of 20\. /);
  });
  it("the share is what the engine asks for (PortfolioBuilder.place_share), or its cap", () => {
    expect(example(eff({ size_by: "same" }), []).share).toBe("2%"); // 60% in 30 places
    expect(example(eff({ size_by: "same", max_exposure_pct: 100, min_cash_pct: null, max_names: 10 }), []).share).toBe("9.7%"); // the 3% reserve
    expect(example(eff({ size_by: "score", max_names: 20 }), []).share).toBe("up to 4.5%");
    expect(example(eff({ size_by: "swings" }), []).share).toBe("up to 15%"); // Balanced's own cap for one stock
  });
  it("the check bars round up as the rule does", () => { expect(checkRows(eff({ enter_top_pct: 20 }), 21)[2].value).toBe("5"); });
});
