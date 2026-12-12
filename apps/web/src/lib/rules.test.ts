// Decision 25, the rule-card builder (#1341 #1342): the grammar stays the grammar, the words say what the rule does,
// nothing blocks or unblocks a freeze by accident, and a result screen never shows a figure the server did not send.
import { describe, expect, it } from "vitest";
import {
  DEFAULT_FIELDS, ENTER_MAX, ENTER_MIN, LIST_MIN, STAY_MAX, autoName, budgetFrom, budgetLine, factsLine, fieldsFrom, freezeBlocker,
  lockedRows, mayExperiment, nextMonday, nextMonth, normalise, ordersFrom, readBack, ruleFrom, sentence, stateLine, tiles, toggleSignal,
  verdict, withEnter, withStay, type RuleFields,
} from "./rules";

const f = (o: Partial<RuleFields> = {}): RuleFields => ({ ...DEFAULT_FIELDS, signals: ["trend_12_1"], ...o });
const budget = { limit: 3, used: 1, left: 2, resetsOn: "2027-01-01" };
const okList = { name: "AI", accepted: 24, refused: [], checking: 0 };

describe("the grammar (decision 25 section 2 point 1)", () => {
  it("has five fields and none for price, size, stop or exit", () => {
    expect(Object.keys(DEFAULT_FIELDS).sort()).toEqual(["cadence", "enterN", "filter", "list", "signals", "stayM", "universe", "weekday"]);
    expect(Object.keys(DEFAULT_FIELDS).join()).not.toMatch(/price|size|stop|exit|qty|weight/i);
  });
  it("keeps N in 10..50 and M in N..150, whatever is stored", () => {
    const x = normalise({ enterN: 3, stayM: 1 });
    expect([x.enterN, x.stayM]).toEqual([ENTER_MIN, ENTER_MIN]);
    expect(normalise({ enterN: 99, stayM: 999 })).toMatchObject({ enterN: ENTER_MAX, stayM: STAY_MAX });
    expect(withEnter(f({ enterN: 30, stayM: 35 }), 40).stayM).toBe(40);
    expect(withStay(f({ enterN: 30 }), 10).stayM).toBe(30);
  });
  it("allows one or two signals from the menu; a third replaces the second; unknown ones are dropped", () => {
    expect(toggleSignal(["trend_12_1", "calm"], "near_52w_high")).toEqual(["trend_12_1", "near_52w_high"]);
    expect(toggleSignal(["trend_12_1"], "trend_12_1")).toEqual([]);
    expect(normalise({ signals: ["calm", "calm", "rsi" as never, "trend_12_1", "above_200d"] }).signals).toEqual(["calm", "trend_12_1"]);
  });
  it("reads the storage's snake_case fields", () => {
    expect(fieldsFrom({ universe: "list", list_name: "AI", signals: ["calm"], enter_n: 20, stay_m: 40, cadence: "monthly", weekday: 4, market_filter: "index_trend" }))
      .toEqual({ universe: "list", list: "AI", signals: ["calm"], enterN: 20, stayM: 40, cadence: "monthly", weekday: 4, filter: "index_trend" });
  });
});

describe("your rule in words", () => {
  it("uses the Rule page's five labels and says what each field does", () => {
    const w = readBack(f({ signals: ["trend_12_1", "calm"], filter: "index_trend", weekday: 5 }));
    expect(w.map((l) => l.label)).toEqual(["Picks from", "Looks for", "Holds", "Decides", "Stays out when"]);
    expect(w[1].text).toContain("keeps only stocks that are also the calmest");
    expect(w[2].text).toBe("up to 30 stocks, bought from the top 30 of the list. It keeps a stock until it falls below rank 54");
    expect(w[3].text).toContain("after Friday's close");
    expect(w[3].text).toContain("(Monday)");
    expect(w[4].text).toContain("below its 200-day average");
  });
  it("has no number about the future (no return, no trade count)", () => {
    const all = readBack(f()).map((l) => l.text).join(" ") + sentence(f());
    expect(all).not.toMatch(/return|a year|trades a|per month|%/);
  });
  it("names a rule nobody named", () => {
    expect(autoName(f())).toBe("12-month trend, weekly");
    expect(autoName(f({ signals: [], cadence: "monthly" }))).toBe("New rule, monthly");
  });
  it("the locked panel comes from the level", () => {
    const rows = lockedRows("conservative");
    expect(rows.map((r) => r.label)).toContain("The stop line");
    expect(rows.find((r) => r.label === "Invested share")?.value).toBe("up to 30% of the pot in stocks");
  });
});

describe("what blocks Freeze and test", () => {
  it("a missing signal, a missing why, no storage, a used-up budget", () => {
    expect(freezeBlocker(f({ signals: [] }), "x", null, budget, true)).toMatch(/looks for/);
    expect(freezeBlocker(f(), "  ", null, budget, true)).toMatch(/why/);
    expect(freezeBlocker(f(), "x", null, budget, false)).toMatch(/not ready yet/);
    expect(freezeBlocker(f(), "x", null, { ...budget, left: 0 }, true)).toBe("No tests left this month. Next test available on Fri 1 Jan 2027.");
    expect(freezeBlocker(f(), "x", null, budget, true)).toBeNull();
  });
  it("a list with a refused ticker, one still checking, or fewer than 20 accepted", () => {
    const L = f({ universe: "list", list: "AI" });
    expect(freezeBlocker(L, "x", { ...okList, refused: ["FSLY"] }, budget, true)).toMatch(/refused ticker \(FSLY\)/);
    expect(freezeBlocker(L, "x", { ...okList, checking: 2 }, budget, true)).toMatch(/Checking 2 tickers/);
    expect(freezeBlocker(L, "x", { ...okList, accepted: LIST_MIN - 1 }, budget, true)).toMatch(/at least 20/);
    expect(freezeBlocker(L, "x", okList, budget, true)).toBeNull();
    expect(freezeBlocker(f({ universe: "list", list: null }), "x", null, budget, true)).toMatch(/Choose one of your lists/);
  });
  it("the budget line never invents a count", () => {
    expect(budgetLine(null)).toBe("Tests left this month: not available yet (3 a month)");
    expect(budgetLine(budgetFrom({ limit: 3, used: 1 }))).toBe("Tests left this month: 2 of 3");
    expect(budgetFrom({ limit: 3 })).toBeNull();
    expect(nextMonth(new Date("2026-12-12T20:00:00Z"))).toBe("2027-01-01");
  });
});

describe("results (R6): words first, four tiles, nothing invented", () => {
  const raw = { id: 7, name: "Quality dip", state: "did_not_pass", idea_no: 5, fields: { signals: ["calm"] },
    result: { tested_on: "2027-03-03", after_costs: 1.1, double_costs: 0.2, luck_lo: -2, luck_hi: 4.1, detectable: 3, deepest_fall: 18, spy_deepest_fall: 24, invested_avg: 82, trades_week: 6 } };
  it("did not pass, ahead but within luck", () => {
    const r = ruleFrom(raw)!;
    expect(verdict(r)).toEqual({ head: "Did not pass.", body: "After costs it was ahead of the same amount in SPY, but not by more than luck would explain." });
    const t = tiles(r.result);
    expect(t).toHaveLength(4);
    expect(t.map((x) => x.value)).toEqual(["+1.1% a year", "+0.2% a year", "yes", "above 3.0% a year"]);
    expect(factsLine(r.result)).toBe("Deepest fall 18% (SPY 24%) · invested on average 82% · about 6 trades a week");
    expect(stateLine(r)).toBe("Did not pass (Wed 3 Mar 2027) · idea 5 of yours");
  });
  it("a figure the server did not send is a dash with 'not available yet'", () => {
    const t = tiles(ruleFrom({ ...raw, result: { tested_on: "2027-03-03" } })!.result);
    expect(t.every((x) => x.value === "—" && x.note === "not available yet")).toBe(true);
    expect(tiles(null)).toHaveLength(4);
  });
  it("queued says when tests start; could not run says what is missing", () => {
    expect(verdict(ruleFrom({ ...raw, state: "queued", result: null })!).head).toBe("Queued: tests start after Wed 16 Dec.");
    expect(verdict(ruleFrom({ ...raw, state: "could_not_run", result: { missing: "prices for CRWV" } })!).body).toMatch(/^Missing: prices for CRWV\./);
  });
  it("only a rule that passed may start a paper experiment", () => {
    expect(mayExperiment(ruleFrom({ ...raw, state: "passed" })!)).toBe(true);
    for (const s of ["did_not_pass", "queued", "could_not_run", "draft", "retired"]) expect(mayExperiment(ruleFrom({ ...raw, state: s })!)).toBe(false);
  });
  it("an unknown state reads as a draft; a row without an id is dropped", () => {
    expect(ruleFrom({ ...raw, state: "live_money" })!.state).toBe("draft");
    expect(ruleFrom({ name: "x" })).toBeNull();
  });
});

describe("R7 and R8", () => {
  it("an experiment starts on the next Monday", () => {
    expect(nextMonday(new Date("2026-12-12T20:00:00Z"))).toBe("2026-12-14");
    expect(nextMonday(new Date("2026-12-14T08:00:00Z"))).toBe("2026-12-21");
  });
  it("an order list drops rows without a stock or a positive amount", () => {
    const o = ordersFrom({ week: "2027-01-11", orders: [{ side: "buy", symbol: "cost", shares: 6, reason: "new" }, { side: "buy", symbol: "X", shares: 0 }, { side: "sell" }] });
    expect(o?.orders).toEqual([{ side: "buy", symbol: "COST", shares: 6, reason: "new", sharePct: null }]);
    expect(ordersFrom({ orders: [] })).toBeNull();
  });
});
