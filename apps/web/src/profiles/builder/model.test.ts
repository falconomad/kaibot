// The single rule builder's pure parts: every setting has its step, the signals' shares, old rule cards as steps, what an idea
// in words may set, and the pictures' stories.
import { NAME } from "../../brand/brand";
import { describe, expect, it } from "vitest";
import { capsWith } from "../custom/testkit-custom";
import { checkTyped, crossErrors, effective, fieldMap, netsOff, refusal, sentence, show } from "../custom/model";
import type { Capabilities, Settings } from "../custom/contract";
import { asSaved, type ListRef } from "../custom/universe";
import { NEW_KEYS, STARTS, withBuilder } from "./fields";
import { STEPS, exitsFromWords, fromCard, lines, picked, reshared, stepOfKey, toggled, withPicked, withoutExits, figuresLeft, readable, autoName, withRule } from "./model";
import { jumpNote, resizeNote, trendExitWords, versionWords } from "./words";
import { builderCaps } from "./testkit-builder";
import { potRows, stopStory } from "./pictures";
import { MAY_HAVE_ARRIVED } from "../../lib/errorwords";
import { DEFAULT_FIELDS, normalise } from "../../lib/rules";

const CAPS = builderCaps();
const eff = (s = {}) => effective(CAPS, s);

describe("the steps", () => {
  it("hold every setting once; only the level's number source stays off the pages", () => {
    const keys = STEPS.flatMap((s) => s.keys);
    expect(new Set(keys).size).toBe(keys.length);
    expect(CAPS.fields.map((f) => f.key).filter((k) => !keys.includes(k))).toEqual([]);
    expect(stepOfKey("take_profit_pct")).toBe(7);
    expect(stepOfKey("no_such")).toBe(-1);
  });
  it("Come back slowly says what the rule's own rhythm gets (R1-QUANT-4)", () => {
    const f = CAPS.fields.find((x) => x.key === "market_come_back")!;
    expect(sentence(f, eff({}))).toBe("Buys in 3 steps over 3 weeks when the market is strong again.");
    for (const schedule of ["two_weeks", "monthly", "quarterly"]) expect(sentence(f, eff({ schedule }))).toBe("On a decision day in the first 2 weeks after a weak market it buys only part. Later it buys everything at once.");
  });
  it("a setting the server does not have yet is closed, and the server's own row wins", () => {
    const f = withBuilder(capsWith("all")).fields;
    expect(f.filter((x) => NEW_KEYS.has(x.key)).every((x) => !x.live)).toBe(true);
    const mine = { ...f.find((x) => x.key === "stop_loss_pct")!, live: true, min: 2 };
    const c = capsWith("all");
    expect(withBuilder({ ...c, fields: [...c.fields, mine] }).fields.filter((x) => x.key === "stop_loss_pct")).toEqual([mine]);
  });
  it("a number that is switched on starts inside its own range", () => {
    for (const [k, v] of Object.entries(STARTS)) { const f = CAPS.fields.find((x) => x.key === k)!; expect(v >= f.min! && v <= f.max!, k).toBe(true); }
  });
  it("say themselves in one line each", () => {
    const w = lines(CAPS, eff({ rule: "own_rule", own_signal: "calm", stop_loss_pct: 8, trailing_stop_pct: 12, take_profit_pct: 25 }));
    expect(w.stop.long).toContain("8% below what you paid");
    expect(w.profit.long.toLowerCase()).toContain("25% up");
    for (const s of STEPS) expect(w[s.id].short, s.id).toBeTruthy();
  });
});

describe("the signals", () => {
  it("always share 100%, three at the most and one at the least", () => {
    let xs = picked(eff({}));
    expect(xs).toEqual([{ id: "trend_90", share: 100 }]);
    expect(toggled(xs, "trend_90")).toEqual(xs);
    xs = toggled(toggled(xs, "calm"), "near_high");
    expect(xs).toHaveLength(3); expect(xs.reduce((a, x) => a + x.share, 0)).toBe(100);
    expect(toggled(xs, "busy")).toEqual(xs);
    const y = reshared(xs, 0, 70);
    expect(y[0].share).toBe(70); expect(y.reduce((a, x) => a + x.share, 0)).toBe(100);
    expect(Math.min(...reshared(xs, 0, 100).map((x) => x.share))).toBe(1);
  });
  it("come back from the settings as they went in", () => {
    const xs = [{ id: "calm" as const, share: 60 }, { id: "busy" as const, share: 40 }];
    expect(picked(eff(withPicked(eff({}), xs)))).toEqual(xs);
  });
});

describe("where a rule comes from", () => {
  it("an old rule card becomes settings the builder knows", () => {
    const s = readable(CAPS, fromCard(normalise({ ...DEFAULT_FIELDS, signals: ["near_high", "calm"] })));
    expect(picked(eff(s)).map((x) => x.id)).toEqual(["near_high", "calm"]);
    expect(Object.keys(s).every((k) => CAPS.fields.some((f) => f.key === k))).toBe(true);
    expect(autoName(eff(s))).toBeTruthy();
  });
  it("a stop or a gain comes only from the number the owner typed", () => {
    expect(exitsFromWords("calm stocks near their high, sell if one drops 8%")).toEqual({ stop_loss_pct: 8 });
    expect(exitsFromWords("calm stocks near their high")).toEqual({});
    expect(exitsFromWords("sell if it falls 10% below its high")).toEqual({ trailing_stop_pct: 10 });
    expect(exitsFromWords("trailing stop 12% and take profit at 25%")).toEqual({ trailing_stop_pct: 12, take_profit_pct: 25 });
    for (const x of ["stop loss 8%", "stop loss at 8%", "sell if one drops more than 8%", "sell when a stock falls by 8%", "sell if it is down 8%"]) expect(exitsFromWords(x), x).toEqual({ stop_loss_pct: 8 });
    // words that make the figure mean something else: not read, never guessed
    for (const x of ["sell everything if the market falls 10%", "never sell because it drops 8%", "don't sell if one drops 8%", "sell half if one gains 20%", "sell if it drops 5% in a day", "sell if the pot loses 10%", "sell when it falls out of the top 20%", "sell when it drops below the top 30%",
      "sell stocks that fall in the bottom 20%", "without a stop loss of 8%", "sell if the sector drops 10%", "sell when RSI rises above 70%", "sell if it rises less than 5%",
      "sell the losers and buy stocks up 10%", "sell 50% when up 20%", "sell if volume drops 20%", "sell if volatility rises over 30%"]) expect(exitsFromWords(x), x).toEqual({});
    expect(withoutExits("calm stocks near their high, sell if one drops 8%")).not.toMatch(/8/);
  });
  it("only the words of the stop or gain are taken out of an idea; the rest goes to the drafter", () => {
    for (const [idea, rest] of [["Calm stocks with a stop loss of 8%", "Calm stocks"], ["calm stocks near their high, sell if one drops 8%", "calm stocks near their high"],
      ["Steady risers with a trailing stop of 12% and take profit at 25%", "Steady risers"], ["sell if it falls 10% below its high", ""], ["stop loss 8% below what I paid", ""],
      ["a stop loss of 8% on calm stocks", "on calm stocks"], ["never sell because it drops 8%", "never sell because it drops 8%"], ["take profit at 25%, calm stocks", "calm stocks"]])
      expect(withoutExits(idea), idea).toBe(rest);
  });
  it("a figure of an idea that is not set is named: how many stocks, a share", () => {
    expect(figuresLeft("Hold the 10 calmest stocks")).toEqual(["how many stocks (10)"]);
    expect(figuresLeft("the top 20 by momentum")).toEqual(["how many stocks (20)"]);
    expect(figuresLeft("the ten calmest stocks", 10)).toEqual(["how many stocks (10)"]);
    expect(figuresLeft("calm stocks, never more than 5% in one")).toEqual(["5%"]);
    for (const x of ["calm stocks near their 52-week high", "stocks of the S&P 500 above their 200-day average", "best 12 month risers"]) expect(figuresLeft(x, 30), x).toEqual([]);
  });
  it("a net at its widest is off, as the server and the engine count it; its number stays on the row", () => {
    const WIDE = { max_name_pct: 100, max_sector_pct: 100, max_gap_loss_pct: 100, run_end_pct: 100, min_cash_pct: 0, daily_loss_pct: 20 };
    expect(netsOff(CAPS, eff(WIDE)).sort()).toEqual(Object.keys(WIDE).sort());
    expect(netsOff(CAPS, eff({ max_name_pct: 99, min_cash_pct: 1, run_end_pct: 99, max_exposure_pct: 100 }))).toEqual([]);
    expect(show(fieldMap(CAPS).get("max_name_pct")!, 100)).toBe("100%");
    expect(lines(CAPS, eff({ trend_exit: false }), []).nets).toEqual({ short: "1 off on other steps", long: "1 off on other steps: Trend breaks" });
    expect(lines(CAPS, eff({}), []).nets.short).toBe("All on");
  });
  it("no sector left is said before the server refuses it", () => {
    expect(crossErrors(eff({ universe: "sectors", universe_sectors: [] }))).toHaveProperty("universe_sectors");
    expect(crossErrors(eff({ universe: "sectors", universe_sectors: ["XLK"] }))).toEqual({});
  });
});

describe("the pictures", () => {
  it("sell where the owner's stop says", () => {
    expect(stopStory(eff({}))).toMatchObject({ sold: -1, stop: null });
    expect(stopStory(eff({ stop_loss_pct: 8 })).say).toMatch(/^Bought at \$100\. The stop loss sells it at about \$/);
    expect(stopStory(eff({ stop_loss_pct: 8, trailing_stop_pct: 12 })).say).toContain("trailing stop");
  });
  it("never show more than the pot", () => {
    const cash = (s: object) => potRows(eff({ max_exposure_pct: 100, ...s })).filter((x) => /stocks|Cash/.test(x.name)).map((x) => x.value);
    expect([cash({ min_cash_pct: 1 }), cash({ min_cash_pct: 10 }), cash({ min_cash_pct: null })]).toEqual([["97%", "3%"], ["90%", "10%"], ["97%", "3%"]]); // the larger of the two, as the engine (R40-WEB-4)
    for (const s of [{}, { max_exposure_pct: 100, min_cash_pct: 20, max_name_pct: 100 }]) for (const r of potRows(eff(s))) expect(r.share).toBeLessThanOrEqual(100);
  });
});

describe("the words say what the engine does (audit 8, round 7)", () => {
  const L = (s: Settings, lists: ListRef[] = []) => lines(CAPS, eff({ rule: "own_rule", own_signal: "calm", ...s }), lists);
  it("the trend exit also sells after a big one-day move; the 12-1 band has no trend exit", () => {
    expect(L({}).profit.long).toContain("when it falls below its 100-day average or when it moves more than 15% in one day");
    expect(L({ rule: "mom_12_1_band" }).profit.long).not.toContain("average");
    expect(trendExitWords(eff({}))).toContain("more than 15% in one day"); expect(trendExitWords(eff({ rule: "mom_12_1_band" }))).toContain("Does nothing");
    expect(jumpNote(eff({ check_jump_max: 25 }))).toContain("15% is the limit");
    for (const s of [{}, { check_jump_max: 10 }, { check_jump_max: 25, trend_exit: false }]) expect(jumpNote(eff(s))).toBeNull();
  });
  it("cash aside limits what can be in stocks (R73-WEB-2)", () => {
    const most = (x: Settings) => L(x).size.long.split(", ").at(-1);
    expect(most({ max_exposure_pct: 100, min_cash_pct: 50 })).toBe("50% in stocks at most"); expect(most({ max_exposure_pct: 40, min_cash_pct: 50 })).toBe("40% in stocks at most");
    expect(most({ max_exposure_pct: 100, min_cash_pct: 0 })).toBe("100% in stocks at most");
  });
  it("sizes back in line, off: what still happens", () => {
    expect(resizeNote(eff({}))).toContain("every second week"); expect(resizeNote(eff({ schedule: "monthly" }))).toContain("every second decision"); expect(resizeNote(eff({ market_action: "hold_half" }))).toContain("at every decision"); expect(resizeNote(eff({ rule: "mom_12_1_band" }))).toContain("once, when it buys"); expect(resizeNote(eff({ resize_off_pct: 5 }))).toBeNull();
  });
  it("half a stop is said in the review and on the picture", () => {
    const s = { stop_loss_pct: 8, stop_sell_part: "half" };
    expect(L(s).stop).toEqual({ short: "8% below, sells half", long: "Half of it 8% below what you paid. The rest at the next stop" });
    expect(stopStory(eff(s)).say).toMatch(/sells half of it at about \$\d+, the rest at the next stop\.$/);
  });
  it("no step says Off while one of its limits is on", () => {
    const none = { daily_loss_pct: null, run_end_pct: null };
    expect(L(none).loss.short).toBe("Off");
    for (const [k, w] of [["week_loss_pct", "4% a week"], ["month_loss_pct", "4% a month"], ["losing_sales_max", "4 losing sales"]]) expect(L({ ...none, [k]: 4 }).loss.short).toBe(w);
    expect(L({ losing_sales_max: 4 }).loss.long).toContain("4 losing sales in a row"); expect(L({ break_even_pct: 10 }).stop.short).toBe("No loss after 10% up");
  });
  it("how many checks must pass, as the engine counts them", () => {
    const two = { check_price_min: 10, check_traded_min: 100 }, four = { ...two, check_jump_max: 15, check_near_high: 25 };
    expect(L({ ...two, checks_needed: "any_3" }).checks.long).toBe("2 checks on, all must pass"); expect(L({ check_price_min: 10, checks_needed: "all_but_one" }).checks).toEqual({ short: "1 on", long: "1 check on, it must pass" });
    expect(L({ ...four, checks_needed: "any_3" }).checks.short).toBe("4 on, any 3 must pass"); expect(L({ ...two, checks_needed: "all_but_one" }).checks.short).toBe("2 on, all but one must pass");
  });
  it("the first check makes trend momentum the owner's own rule with the same signal, and nothing else changes", () => {
    const first = withRule(CAPS, eff({}), { check_price_min: 20 });
    expect(first).toMatchObject({ rule: "own_rule", own_signal: "trend_90", check_price_min: 20 });
    expect(first).not.toHaveProperty("check_jump_max"); expect(first).not.toHaveProperty("check_average"); // its trend exit filters the buys already
    expect(withRule(CAPS, eff({ trend_exit: false }), { check_price_min: 20 })).toMatchObject({ check_jump_max: 15, check_average: "100" });
    expect(withRule(CAPS, eff({ rule: "own_rule", own_signal: "calm" }), { check_price_min: 20 })).toEqual({ check_price_min: 20 });
    expect(withRule(CAPS, eff({}), { stop_loss_pct: 8 })).toEqual({ stop_loss_pct: 8 }); expect(withRule(CAPS, eff({}), { checks_needed: "any_3" })).toEqual({ checks_needed: "any_3" });
  });
  it("the last check off, or the added signal gone: trend momentum again, unless the own rule is what is saved", () => {
    for (const start of [{}, { trend_exit: false }] as Settings[]) {
      const on = { ...eff(start), ...withRule(CAPS, eff(start), { check_price_min: 20 }) }, off = { ...on, ...withRule(CAPS, on, { check_price_min: null }) };
      expect(on.rule).toBe("own_rule"); expect(off).toEqual(eff(start));
      const two = { ...eff(start), ...withRule(CAPS, eff(start), withPicked(eff(start), toggled(picked(eff(start)), "calm"))) };
      expect({ ...two, ...withRule(CAPS, two, withPicked(two, toggled(picked(two), "calm"))) }).toEqual(eff(start));
      expect(withRule(CAPS, on, { check_price_min: null }, "own_rule")).toEqual({ check_price_min: null });
    }
    const on = { ...eff({}), ...withRule(CAPS, eff({}), { check_price_min: 20 }), trend_exit: false }; // the trend exit off in between
    expect({ ...on, ...withRule(CAPS, on, { check_price_min: null }) }).toEqual(eff({ trend_exit: false }));
    const more = { ...eff({}), ...withRule(CAPS, eff({}), { check_price_min: 20, check_rise_6m: true }) };
    expect(withRule(CAPS, more, { check_price_min: null })).toEqual({ check_price_min: null });
  });
  it("the 12-month band takes no check: the engine has none for it", () => {
    expect(withRule(CAPS, eff({ rule: "mom_12_1_band" }), { check_price_min: 20, stop_loss_pct: 8 })).toEqual({ stop_loss_pct: 8 });
  });
  it("a saved rule shows the stocks it trades, not today's list", () => {
    const e = eff({ universe: "list", universe_list_id: 4, universe_symbols: ["AAPL", "KO", "MSFT", "NVDA", "XOM"] }), now = { id: 4, name: "Mine", size: 1, symbols: ["AAPL"] };
    const say = (ls: ListRef[], known = true) => lines(CAPS, e, asSaved(e, ls, known)).stocks.long;
    expect(say([now])).toBe("5 stocks: Mine, as it was when you saved"); expect(say([])).toBe("5 stocks: a list you deleted since"); expect(say([], false)).toBe("5 stocks: your list");
    expect(say([{ ...now, size: 5, symbols: ["XOM", "NVDA", "MSFT", "KO", "AAPL"] }])).toBe("5 stocks: Mine");
  });
  it("a deleted list is said in words", () => {
    expect(refusal({ code: "22023", message: "universe_list_id is not one of your lists", hint: "universe_list_id" }, CAPS)).toEqual({ text: "Which stocks: the list this rule used was deleted. Pick another one.", key: "universe_list_id" });
  });
  it("the server's own sentence names the product as this app does (R2-APP-2)", () => {
    const text = refusal({ code: "22023", message: "Kaibo has no daily prices for ARE: it trades S&P 500 stocks only. Take it off the list.", hint: "universe_list_id" }, CAPS).text;
    expect(text).toContain(`${NAME} has no daily prices for ARE`); expect(text).not.toContain("Kaibo ");
  });
  it("a save without the server's no may have arrived; a no keeps no programmer's text", () => {
    expect(refusal(new TypeError("Failed to fetch"), CAPS).text).toBe(MAY_HAVE_ARRIVED);
    expect(refusal({ code: "57014", message: "canceling statement due to statement timeout" }, CAPS).text).toBe("The profile could not be saved: the database took too long to answer. Try again in a moment.");
  });
  it("an earlier version says what it changed, by name (R2-APP-6)", () => {
    const v = (was: Settings, is: Settings, ls: ListRef[] = []) => versionWords(CAPS, is, was, ls), five = ["AAPL", "MSFT", "NVDA", "JPM", "XOM"], list = (id: number, universe_symbols: string[]) => ({ universe: "list", universe_list_id: id, universe_symbols });
    expect(v(list(1, five), list(1, [...five.slice(0, 4), "CVX"]))).toBe("Stocks: added CVX, took out XOM");
    expect(v(list(1, five), list(7, ["GE", "CAT", "HD", "V", "KO"]))).toBe("Stocks: another list");
    expect(v(list(1, five), list(7, ["GE"]), [{ id: 7, name: "Big ones", size: 1 }])).toBe("Stocks: a list of 5 stocks to Big ones");
    expect(v({ universe: "picked", universe_symbols: five }, { universe: "picked", universe_symbols: ["GE"] })).toBe("Stocks: added GE, took out AAPL, MSFT, NVDA and 2 more");
    expect(v({ universe: "sectors", universe_sectors: ["XLE"] }, { universe: "sectors", universe_sectors: ["XLK"] })).toBe("Sectors: added Technology, took out Energy");
    expect(v({}, { universe: "sectors", universe_sectors: ["XLK", "XLE"] })).toBe("Stocks: the S&P 500 to Technology, Energy");
    expect(v({ universe_exclude: ["XOM"] }, { universe_exclude: ["CVX"] })).toBe("Never buy: added CVX, took out XOM");
    expect(v({}, { rule: "own_rule", own_signal: "calm" })).toBe("Ranks by: Steady 90-day rise to Calmest");
    expect(v({ rule: "own_rule", own_signal: "calm", own_weight: 100 }, { rule: "own_rule", own_signal: "calm", own_signal_2: "busy", own_weight: 60, own_weight_2: 40 })).toBe("Ranks by: Calmest to Calmest 60%, busier than usual 40%");
    expect(v({}, { rule: "mom_12_1_band" })).toBe("Ranks by: Steady 90-day rise to Strongest 12-month trend, The rule Trend momentum to 12-1 momentum band");
    expect(v({}, { rule: "own_rule", check_average: "200" })).toBe("The rule Trend momentum to Your own signals, Above its own average price none to 200 days");
    expect(v({ stop_loss_pct: 10 }, { stop_loss_pct: 8, take_profit_pct: 25, max_names: 20 })).toMatch(/ and 1 more$/);
    // no choice of any setting is shown as its code
    for (const f of CAPS.fields.filter((x) => x.options && !/^own_signal|^universe/.test(x.key))) for (const o of f.options!) if (o !== f.default) expect(v({}, { rule: "own_rule", [f.key]: o }), `${f.key} ${o}`).not.toMatch(/[a-z]_[a-z]/);
  });
  it("\"percent\" is %, and a number that was not used is named (R2-APP-8)", () => {
    const t = "Calm stocks near their high, sell if one drops 8 percent";
    expect(exitsFromWords(t)).toEqual({ stop_loss_pct: 8 }); expect(withoutExits(t)).toBe("Calm stocks near their high"); expect(figuresLeft(withoutExits(t))).toEqual([]);
    expect(exitsFromWords("calm stocks, stop loss of 8 per cent, take profit at 25 pct")).toEqual({ stop_loss_pct: 8, take_profit_pct: 25 });
    expect(exitsFromWords("sell if one drops 8 percent of the pot")).toEqual({}); expect(figuresLeft("sell if one drops 8 percent of the pot")).toEqual(["8%"]);
    const left = (x: string) => figuresLeft(withoutExits(x));
    expect(left("strong trend stocks, sell after 30 days")).toEqual(["30 days"]); expect(left("strong stocks, sell after 90 days")).toEqual(["90 days"]);
    expect(left("top 10 of the S&P 500 by 12-month trend, price above $20, RSI under 70")).toEqual(["how many stocks (10)", "$20", "70"]);
    expect(left("the steadiest 90-day rise near the 52-week high while SPY is above its 200-day average")).toEqual([]); expect(left("above its 50-day average")).toEqual(["50-day"]);
  });
});

it("\"Tell me when it trades\" promises what the server sends: what a day's trades were, not a message each (R2-APP-12)", () => {
  expect(sentence(fieldMap(CAPS).get("notify_trades")!, effective(CAPS, {}))).toBe("On a day it trades, your phone says what it bought and sold. Notifications must be on in Settings.");
});

describe("R20-APP-1: a number typed in the rule builder", () => {
  const field = (key: string) => withBuilder({ fields: [] } as unknown as Capabilities).fields.find((f) => f.key === key)!;
  it.each([["test_pot", "10,000", 10_000], ["test_pot", "10.000", 10_000], ["test_pot", "$100,000.00", 100_000], ["test_pot", "1,000,000", 1_000_000], ["test_pot", "5000,00", 5000], ["check_traded_min", "1,000", 1000], ["check_traded_min", "100", 100],
    ["check_price_min", "1,000", 1000], ["check_price_min", "12,5", 12.5], ["check_price_min", "12.50", 12.5], ["max_traded_pct", "0,5", 0.5], ["max_traded_pct", "0.125", 0.125], ["stop_loss_pct", "8%", 8]])("%s: %s is %s", (key, text, value) => {
    expect(checkTyped(field(key), text)).toEqual({ value });
  });
  it.each([["check_traded_min", "50,000"], ["check_price_min", "0.125"], ["test_pot", "950,00"], ["test_pot", ""], ["test_pot", "abc"], ["test_pot", "-5000"]])("%s: %s is refused", (key, text) => {
    expect(checkTyped(field(key), text)).toHaveProperty("error");
  });
});
