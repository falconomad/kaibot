// The single rule builder (owner-approved designs of 23 Dec 2026): the settings of migrations 0113 to 0117 and the ones
// that come after them, as this dashboard knows them. The server's list wins, field by field; a setting the server does
// not have yet is drawn from here, closed (`live: false`, "arrives with the next kaibo release"), and never sent. Pure:
// web and phones.
import type { Capabilities, FieldGroup, FieldType, Json, ProfileField } from "../custom/contract";

type Extra = Partial<Pick<ProfileField, "options" | "min" | "max" | "step" | "unit" | "off_ok" | "default">>;
const f = (key: string, group: FieldGroup, type: FieldType, label: string, help: string, x: Extra = {}): ProfileField => ({
  key, group, type, label, help, warning: null, options: null, min: null, max: null, step: null, unit: null, off_ok: false, is_net: false,
  default: null, by_level: false, kinds: ["custom"], live: false, main_run_only: false, ...x });
const num = (min: number, max: number, step: number, unit: "%" | "names" | null = null, d: Json = null): Extra => ({ min, max, step, unit, default: d, off_ok: d === null });
const one = (options: string[], d: string): Extra => ({ options, default: d });

export const SIGNAL_IDS = ["trend_90", "mom_12_1", "mom_6_1", "beats_market", "near_high", "above_avg_100", "dip_in_trend", "calm", "low_beta", "busy"] as const;
export type SignalKey = (typeof SIGNAL_IDS)[number];

const FALLBACK: ProfileField[] = [
  f("own_signal", "algorithm", "enum", "Looks for", "What your own rule ranks the stocks by.", one([...SIGNAL_IDS], "trend_90")),
  f("own_signal_2", "algorithm", "enum", "And also", "A second signal.", one(["none", ...SIGNAL_IDS], "none")),
  f("own_signal_3", "algorithm", "enum", "And also", "A third signal.", one(["none", ...SIGNAL_IDS], "none")),
  f("own_weight", "algorithm", "number", "Share of the first signal", "", num(1, 100, 1, "%", 50)),
  f("own_weight_2", "algorithm", "number", "Share of the second signal", "", num(1, 100, 1, "%", 50)),
  f("own_weight_3", "algorithm", "number", "Share of the third signal", "", num(1, 100, 1, "%", 50)),
  f("own_score", "algorithm", "enum", "How scores are added up", "", one(["place", "distance"], "place")),
  f("check_price_min", "algorithm", "number", "Price at least", "", num(5, 1000, 1)),
  f("check_traded_min", "algorithm", "number", "Traded enough each day", "", num(50, 5000, 10)),
  f("check_jump_max", "algorithm", "number", "No big jumps", "", num(3, 50, 1, "%")),
  f("check_average", "algorithm", "enum", "Above its own average price", "", one(["none", "50", "100", "200"], "none")),
  f("check_near_high", "algorithm", "number", "Close to its high", "", num(1, 80, 1, "%")),
  f("check_rsi_max", "algorithm", "number", "Not overheated", "", num(50, 95, 1)),
  f("check_rise_6m", "algorithm", "bool", "Up over the last months", "", { default: false }),
  f("checks_needed", "algorithm", "enum", "How many must pass", "", one(["all", "all_but_one", "any_3"], "all")),
  f("market_avg_days", "market_filter", "enum", "Average length", "", one(["100", "150", "200"], "200")),
  f("market_fall_pct", "market_filter", "number", "Fallen from its high", "", num(3, 50, 1, "%")),
  f("market_wait_days", "market_filter", "int", "Wait to be sure", "", num(1, 20, 1, null, 1)),
  f("market_action", "market_filter", "enum", "Then do this", "", one(["stop_buying", "hold_half", "sell_all"], "stop_buying")),
  f("market_come_back", "market_filter", "bool", "Come back slowly", "", { default: false }),
  f("trade_day", "algorithm", "enum", "On which day", "", one(["mon", "tue", "wed", "thu", "fri"], "wed")),
  f("new_names_max", "algorithm", "int", "New stocks at a time", "", num(1, 50, 1, "names")),
  f("stop_loss_pct", "sell", "number", "Stop loss", "", num(1, 50, 0.5, "%")),
  f("stop_swings", "sell", "number", "Stop by its own swings", "", num(0.5, 20, 0.5)),
  f("break_even_pct", "sell", "number", "No loss after a gain", "", num(1, 200, 1, "%")),
  f("trailing_stop_pct", "sell", "number", "Trailing stop", "", num(1, 50, 0.5, "%")),
  f("take_profit_pct", "sell", "number", "Take profit", "", num(2, 500, 1, "%")),
  f("max_hold_days", "sell", "int", "Longest time held", "", num(2, 750, 1)),
  f("min_hold_days", "sell", "int", "Shortest time held", "", num(2, 250, 1)),
  f("trend_exit_days", "sell", "enum", "Average length", "", one(["50", "100", "200"], "100")),
  // not in any migration yet: the engine's next pieces
  f("rebuy_wait_days", "algorithm", "int", "Wait before buying back", "", num(1, 250, 1)),
  f("size_by", "limits", "enum", "Size of each buy", "", one(["same", "swings", "score"], "swings")),
  f("spare_in_spy", "limits", "bool", "Unused money", "", { default: false }),
  f("resize_off_pct", "limits", "number", "Bring sizes back in line", "", num(1, 100, 1, "%")),
  f("max_traded_pct", "limits", "number", "Not too big for the stock", "", num(0.1, 10, 0.1, "%")),
  f("stop_sell_part", "sell", "enum", "How much to sell", "", one(["all", "half"], "all")),
  f("profit_sell_part", "sell", "enum", "How much to sell", "", one(["all", "half", "third"], "all")),
  f("week_loss_pct", "limits", "number", "In one week", "", num(1, 40, 0.5, "%")),
  f("month_loss_pct", "limits", "number", "In one month", "", num(1, 60, 0.5, "%")),
  f("losing_sales_max", "limits", "int", "Losing sales in a row", "", num(2, 20, 1)),
  f("orders_max", "limits", "int", "Orders at a time", "", num(1, 120, 1, null, 120)),
  f("test_years", "algorithm", "enum", "How far back", "", one(["2", "5", "all"], "all")),
  f("test_costs", "algorithm", "enum", "Trading costs in the test", "", one(["low", "normal", "high"], "normal")),
  f("test_pot", "algorithm", "number", "Pot to start with", "", num(1000, 1_000_000, 1000, null, 100_000)),
  f("test_nearby", "algorithm", "bool", "Also test nearby numbers", "", { default: false }),
  f("notify_trades", "nets", "bool", "Tell me when it trades", "", { default: false }),
];
export const NEW_KEYS = new Set(FALLBACK.map((x) => x.key));

/** The server's list with the settings it does not have yet, closed. */
export function withBuilder(caps: Capabilities): Capabilities {
  const have = new Set(caps.fields.map((x) => x.key));
  return { ...caps, fields: [...caps.fields, ...FALLBACK.filter((x) => !have.has(x.key))] };
}

/** Where a setting that starts off stands when it is switched on (the figures of the approved designs). */
export const STARTS: Record<string, number> = { check_price_min: 10, check_traded_min: 100, check_jump_max: 15, check_near_high: 25, check_rsi_max: 80, market_fall_pct: 10, new_names_max: 5,
  rebuy_wait_days: 10, resize_off_pct: 10, max_traded_pct: 1, stop_loss_pct: 8, stop_swings: 3, trailing_stop_pct: 12, break_even_pct: 10, take_profit_pct: 25, max_hold_days: 120, min_hold_days: 5,
  week_loss_pct: 4, month_loss_pct: 8, losing_sales_max: 5 };

/** What stands before and after a number on screen, where the server's unit does not say it. */
export const AFFIX: Record<string, [before: string, after: string]> = {
  check_price_min: ["$", ""], test_pot: ["$", ""], check_traded_min: ["$", "m"], rebuy_wait_days: ["", " d"], min_hold_days: ["", " d"], max_hold_days: ["", " d"], stop_swings: ["", "×"],
};

/** The words of the approved designs, by setting (custom/model.ts WORDS reads them). */
export const BUILDER_WORDS: Record<string, { label: string; sentence?: string; options?: Record<string, { label: string; sentence?: string }> }> = {
  own_score: { label: "How scores are added up", options: { place: { label: "By place in the ranking", sentence: "Best stock 1st, next 2nd, and so on" },
    distance: { label: "By how far ahead it is", sentence: "A stock far ahead gets a much better score" } } },
  check_price_min: { label: "Price at least", sentence: "Leaves out cheaper stocks. Below $5 is never bought." },
  check_traded_min: { label: "Traded enough each day", sentence: "Average value traded over 20 days. Below $50m is never bought." },
  check_jump_max: { label: "No big jumps", sentence: "Skips a stock that moved this much in one day, last 90 days." },
  check_average: { label: "Above its own average price", sentence: "Only stocks in an uptrend.", options: { 50: { label: "50 days" }, 100: { label: "100 days" }, 200: { label: "200 days" } } },
  check_near_high: { label: "Close to its high", sentence: "At most this far below its 52-week high." },
  check_rsi_max: { label: "Not overheated", sentence: "Skips a stock that rose too fast, 0 to 100 scale (RSI)." },
  check_rise_6m: { label: "Up over the last months", sentence: "Skips stocks that fell over 6 months." },
  checks_needed: { label: "How many must pass", options: { all: { label: "All of them" }, all_but_one: { label: "All but one" }, any_3: { label: "Any 3" } } },
  market_avg_days: { label: "Average length", options: { 100: { label: "100 days" }, 150: { label: "150 days" }, 200: { label: "200 days" } } },
  market_fall_pct: { label: "Fallen from its high", sentence: "It is this far below its highest price of the year." },
  market_wait_days: { label: "Wait to be sure", sentence: "It must stay weak this many days before anything happens." },
  market_action: { label: "Then do this", options: { stop_buying: { label: "Stop buying", sentence: "Keeps what it has, sells by the normal rules" },
    hold_half: { label: "Hold half", sentence: "Cuts every stock to half its size" }, sell_all: { label: "Sell everything", sentence: "All in cash until the market is strong again" } } },
  market_come_back: { label: "Come back slowly", sentence: "Buys in 3 steps over 3 weeks when the market is strong again." },
  trade_day: { label: "On which day", sentence: "Decided after the close before it. Orders go out that day.", options: { mon: { label: "Mon" }, tue: { label: "Tue" }, wed: { label: "Wed" }, thu: { label: "Thu" }, fri: { label: "Fri" } } },
  new_names_max: { label: "New stocks at a time", sentence: "At most this many new ones in one decision." },
  rebuy_wait_days: { label: "Wait before buying back", sentence: "A stock it just sold stays out this many trading days." },
  size_by: { label: "Size of each buy", options: { same: { label: "The same for each", sentence: "Every stock gets an equal part of the pot" }, swings: { label: "Less of jumpy stocks", sentence: "A calm stock gets more, a jumpy one less" },
    score: { label: "More of the best", sentence: "The higher the score, the bigger the buy" } } },
  spare_in_spy: { label: "Unused money", sentence: "Puts part of the spare cash in the S&P 500 fund." },
  resize_off_pct: { label: "Bring sizes back in line", sentence: "Trims what grew, adds to what shrank, once it is off by this much." },
  max_traded_pct: { label: "Not too big for the stock", sentence: "One buy is at most this share of a stock's daily trading." },
  stop_loss_pct: { label: "Stop loss", sentence: "Sells a stock that falls this far below what you paid." },
  stop_swings: { label: "Stop by its own swings", sentence: "In normal days' moves: a jumpy stock gets more room, a calm one less." },
  break_even_pct: { label: "No loss after a gain", sentence: "Once a stock is up this much, its stop moves to what you paid." },
  trailing_stop_pct: { label: "Trailing stop", sentence: "Moves up with the price. Sells after this fall from the highest price." },
  take_profit_pct: { label: "Take profit", sentence: "Sells when a stock is this far above what you paid." },
  max_hold_days: { label: "Longest time held", sentence: "Sold after this many trading days." },
  min_hold_days: { label: "Shortest time held", sentence: "Not sold by the ranking before this. Stops still work." },
  trend_exit_days: { label: "Average length", options: { 50: { label: "50 days" }, 100: { label: "100 days" }, 200: { label: "200 days" } } },
  stop_sell_part: { label: "How much to sell", sentence: "When a stop is hit.", options: { all: { label: "All of it" }, half: { label: "Half" } } },
  profit_sell_part: { label: "How much to sell", sentence: "The rest runs on.", options: { all: { label: "All of it" }, half: { label: "Half" }, third: { label: "A third" } } },
  week_loss_pct: { label: "In one week", sentence: "No new buys until Monday after this loss." },
  month_loss_pct: { label: "In one month", sentence: "No new buys until next month after this loss." },
  losing_sales_max: { label: "Losing sales in a row", sentence: "Pauses buying for a week after this many." },
  orders_max: { label: "Orders at a time", sentence: "At most this many orders in one decision." },
  test_years: { label: "How far back", sentence: "Longer shows more good and bad times.", options: { 2: { label: "2 years" }, 5: { label: "5 years" }, all: { label: "All" } } },
  test_costs: { label: "Trading costs in the test", options: { low: { label: "Low", sentence: "Half of normal, the best case" }, normal: { label: "Normal", sentence: "What paper runs have shown so far" }, high: { label: "High", sentence: "Twice normal, a hard test" } } },
  test_pot: { label: "Pot to start with", sentence: "Pretend money for the test." },
  test_nearby: { label: "Also test nearby numbers", sentence: "Tries slightly different settings, to see if the result was luck." },
  notify_trades: { label: "Tell me when it trades", sentence: "A message on your phone for each buy and sale." },
};
