// The single rule builder's steps, its signals, and every step in one line (the rail, the review, a saved rule). Pure:
// web and phones. A rule is a Custom profile's settings (custom/model.ts); nothing here is a second set of numbers.
import type { Capabilities, Settings } from "../custom/contract";
import { effective, fieldMap, inUse, label, netsOff, same, show } from "../custom/model";
import { count, fromSettings, sectorName, SECTOR_WORDS, stocksWord, type ListRef } from "../custom/universe";
import type { RuleFields } from "../../lib/rules";
import { capBeside } from "../../lib/experiment";
import { SIGNAL_IDS, type SignalKey } from "./fields";

export type StepId = "stocks" | "signals" | "checks" | "market" | "buying" | "size" | "stop" | "profit" | "loss" | "nets" | "test" | "review";
export interface Step { id: StepId; name: string; title: string; icon: string; keys: string[] }
export const ICONS = {
  stocks: "M12 4 L20 8.5 L12 13 L4 8.5 Z M4 12.5 L12 17 L20 12.5 M4 16.5 L12 21 L20 16.5", trend: "M3 17 L9 11 L13 15 L21 7 M15 7 H21 V13",
  checks: "M4 6 L6 8 L9 4 M4 14 L6 16 L9 12 M13 6 H20 M13 14 H20 M13 20 H20 M5 20 H6", market: "M3 18 L8 12 L12 15 L20 6 M3 21 H21",
  buy: "M12 5 V17 M7 12.5 L12 17.5 L17 12.5 M5 21 H19", size: "M4 20 V13 H9 V20 Z M10 20 V8 H15 V20 Z M16 20 V4 H21 V20 Z",
  stop: "M8 3 H16 L21 8 V16 L16 21 H8 L3 16 V8 Z M8 12 H16", sell: "M12 17 V5 M7 9.5 L12 4.5 L17 9.5 M5 20.5 H19", loss: "M3 7 L9 13 L13 9 L21 17 M15 17 H21 V11",
  safety: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z", flask: "M9 3 H15 M10 3 V9 L5 19 A1.5 1.5 0 0 0 6.5 21 H17.5 A1.5 1.5 0 0 0 19 19 L14 9 V3",
  check: "M5 12 L10 17 L19 7", list: "M9 6 H20 M9 12 H20 M9 18 H20 M4.5 6 H4.51 M4.5 12 H4.51 M4.5 18 H4.51", plus: "M12 5 V19 M5 12 H19", minus: "M5 12 H19", x: "M6 6 L18 18 M18 6 L6 18",
  go: "M9 5 L16 12 L9 19", back: "M15 5 L8 12 L15 19", high: "M4 5 H20 M12 20 V9 M7.5 13.5 L12 9 L16.5 13.5", calm: "M3 12 C6 8 9 8 12 12 C15 16 18 16 21 12",
  half: "M12 3 A9 9 0 1 0 12 21 Z M12 3 A9 9 0 0 1 12 21", grid: "M4 4 H10 V10 H4 Z M14 4 H20 V10 H14 Z M4 14 H10 V20 H4 Z M14 14 H20 V20 H14 Z", clock: "M12 3 A9 9 0 1 0 21 12 A9 9 0 0 0 12 3 M12 7 V12 L15.5 14",
  gear: "M4 7 H14 M18 7 H20 M4 17 H8 M12 17 H20 M16 5 A2 2 0 1 0 16 9 A2 2 0 1 0 16 5 M10 15 A2 2 0 1 0 10 19 A2 2 0 1 0 10 15", doc: "M6 3 H14 L19 8 V21 H6 Z M14 3 V8 H19 M9 13 H15 M9 17 H15",
  spark: "M12 3 L14 10 L21 12 L14 14 L12 21 L10 14 L3 12 L10 10 Z", lock: "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11", play: "M7 4 L19 12 L7 20 Z", search: "M11 4 A7 7 0 1 0 11 18 A7 7 0 1 0 11 4 M16 16 L21 21",
} as const;

export const STEPS: Step[] = [
  { id: "stocks", name: "Stocks", title: "Which stocks?", icon: ICONS.stocks, keys: ["universe", "universe_sectors", "universe_list_id", "universe_symbols", "universe_exclude"] },
  { id: "signals", name: "Signals", title: "How it ranks", icon: ICONS.trend, keys: ["rule", "own_signal", "own_signal_2", "own_signal_3", "own_weight", "own_weight_2", "own_weight_3", "own_score"] },
  { id: "checks", name: "Checks", title: "What must be true?", icon: ICONS.checks, keys: ["checks_needed", "check_price_min", "check_traded_min", "check_jump_max", "check_average", "check_near_high", "check_rsi_max", "check_rise_6m"] },
  { id: "market", name: "Market", title: "When the market is weak", icon: ICONS.market, keys: ["market_filter", "market_avg_days", "market_fall_pct", "market_wait_days", "market_action", "market_come_back"] },
  { id: "buying", name: "Buying", title: "How it buys", icon: ICONS.buy, keys: ["enter_top_pct", "new_names_max", "schedule", "trade_day", "rebuy_wait_days"] },
  { id: "size", name: "Size", title: "How much it buys", icon: ICONS.size, keys: ["level", "max_names", "size_by", "atr_risk_pct", "max_exposure_pct", "max_name_pct", "max_sector_pct", "min_cash_pct", "resize_off_pct", "max_traded_pct", "max_gap_loss_pct"] },
  { id: "stop", name: "Stop loss", title: "Stop loss", icon: ICONS.stop, keys: ["stop_loss_pct", "stop_swings", "trailing_stop_pct", "break_even_pct", "stop_sell_part"] },
  { id: "profit", name: "Take profit", title: "Take profit and selling", icon: ICONS.sell, keys: ["take_profit_pct", "profit_sell_part", "exit_top_pct", "trend_exit", "trend_exit_days", "min_hold_days", "max_hold_days"] },
  { id: "loss", name: "Loss limits", title: "Loss limits", icon: ICONS.loss, keys: ["daily_loss_pct", "week_loss_pct", "month_loss_pct", "run_end_pct", "losing_sales_max", "pass_cap", "orders_max"] },
  { id: "nets", name: "Safety nets", title: "Safety nets", icon: ICONS.safety, keys: ["net_watchdog", "net_deadman", "net_auto_halts", "net_failsafe_stops", "preopen_review"] },
  { id: "test", name: "Test", title: "Test it first", icon: ICONS.flask, keys: ["test_on_past_prices", "test_years", "test_costs", "test_pot", "test_nearby"] },
  { id: "review", name: "Review", title: "Review and save", icon: ICONS.check, keys: ["notify_trades"] },
];
export const PARTS: { name: string; from: number; to: number }[] = [
  { name: "What to buy", from: 0, to: 4 }, { name: "How to buy", from: 4, to: 6 }, { name: "When to sell", from: 6, to: 8 }, { name: "Protection", from: 8, to: 10 }, { name: "Finish", from: 10, to: 12 },
];
export const stepIndex = (id: string | null): number => Math.max(0, STEPS.findIndex((s) => s.id === id));
/** The step a setting stands on, for a refusal that names it. */
export const stepOfKey = (key: string): number => STEPS.findIndex((s) => s.keys.includes(key));

// ---------------------------------------------------------------- the signals

export interface Signal { id: SignalKey; title: string; sub: string; icon: string; part: "Rising" | "Price level" | "Behaviour" }
export const SIGNALS: Signal[] = [
  { id: "trend_90", part: "Rising", icon: ICONS.trend, title: "Steady 90-day rise", sub: "The strongest, steadiest rise over 90 trading days" },
  { id: "mom_12_1", part: "Rising", icon: ICONS.trend, title: "Strongest 12-month trend", sub: "Rose the most over the year, last month not counted" },
  { id: "mom_6_1", part: "Rising", icon: ICONS.trend, title: "Strongest 6-month trend", sub: "Rose the most over 6 months, last month not counted" },
  { id: "beats_market", part: "Rising", icon: ICONS.market, title: "Stronger than the market", sub: "Beat the S&P 500 fund by the most, 6 months" },
  { id: "near_high", part: "Price level", icon: ICONS.high, title: "Nearest its 52-week high", sub: "Closest to the highest price of the past year" },
  { id: "above_avg_100", part: "Price level", icon: ICONS.sell, title: "Furthest above its 100-day average", sub: "Trading furthest above its usual price" },
  { id: "dip_in_trend", part: "Price level", icon: ICONS.back, title: "Short dip in an uptrend", sub: "Fell over the last week while its long trend is up" },
  { id: "calm", part: "Behaviour", icon: ICONS.calm, title: "Calmest", sub: "The smallest daily ups and downs" },
  { id: "low_beta", part: "Behaviour", icon: ICONS.safety, title: "Least tied to the market", sub: "Moves least when the whole market moves" },
  { id: "busy", part: "Behaviour", icon: ICONS.size, title: "Busier than usual", sub: "Traded more than in its last 3 months" },
];
export const signalOf = (id: string): Signal => SIGNALS.find((s) => s.id === id) ?? SIGNALS[0];
export const MAX_SIGNALS = 3;
export interface Picked { id: SignalKey; share: number }

const isSignal = (v: unknown): v is SignalKey => typeof v === "string" && (SIGNAL_IDS as readonly string[]).includes(v);
/** Whole shares that make 100, in the order given; the last takes what rounding leaves. */
function toHundred(ws: number[]): number[] {
  const sum = ws.reduce((a, b) => a + b, 0) || 1;
  const out = ws.map((w) => Math.max(1, Math.round((w / sum) * 100)));
  out[out.indexOf(Math.max(...out))] += 100 - out.reduce((a, b) => a + b, 0);
  return out;
}
/** What the rule ranks by, best share as saved; a built-in rule ranks by its own one signal. */
export function picked(eff: Settings): Picked[] {
  if (eff.rule !== "own_rule") return [{ id: eff.rule === "mom_12_1_band" ? "mom_12_1" : "trend_90", share: 100 }];
  const raw = ([["own_signal", "own_weight"], ["own_signal_2", "own_weight_2"], ["own_signal_3", "own_weight_3"]] as const)
    .flatMap(([s, w]) => { const id = eff[s]; return isSignal(id) ? [{ id, w: typeof eff[w] === "number" ? eff[w] as number : 50 }] : []; });
  const shares = toHundred(raw.map((x) => x.w));
  return raw.map((x, i) => ({ id: x.id, share: shares[i] }));
}
/** Trend momentum's own two filters (docs/prereg/trend_momentum.md: a jump above 15%, the 100-day average), as checks. */
const OWN_TWO: Settings = { check_jump_max: 15, check_average: "100" };
/** The settings of a list of signals. When trend momentum becomes the owner's rule its trend exit goes on filtering the buys;
 *  with that one off its two filters come along as checks, so adding a signal changes the ranking and nothing else. */
export function withPicked(eff: Settings, xs: Picked[]): Settings {
  const list = xs.slice(0, MAX_SIGNALS), at = (i: number) => list[i];
  const kept: Settings = eff.rule !== "trend_momentum" || eff.trend_exit !== false ? {} : Object.fromEntries(Object.entries(OWN_TWO).filter(([k]) => !checkOn(eff, k)));
  return { ...kept, rule: "own_rule", own_signal: at(0)?.id ?? "trend_90", own_signal_2: at(1)?.id ?? "none", own_signal_3: at(2)?.id ?? "none",
    own_weight: at(0)?.share ?? 50, own_weight_2: at(1)?.share ?? 50, own_weight_3: at(2)?.share ?? 50 };
}
/** A tap in "Add a signal": in or out. The last one stays, and a fourth is not taken. A new one starts with a fair share. */
export function toggled(xs: Picked[], id: SignalKey): Picked[] {
  if (xs.some((x) => x.id === id)) {
    if (xs.length === 1) return xs;
    const rest = xs.filter((x) => x.id !== id), s = toHundred(rest.map((x) => x.share));
    return rest.map((x, i) => ({ ...x, share: s[i] }));
  }
  if (xs.length >= MAX_SIGNALS) return xs;
  const n = xs.length + 1, s = toHundred([...xs.map((x) => (x.share * (n - 1)) / n), 100 / n]);
  return [...xs, { id, share: 0 }].map((x, i) => ({ ...x, share: s[i] }));
}
/** One share moved; the others give or take in proportion, so they always make 100. */
export function reshared(xs: Picked[], i: number, share: number): Picked[] {
  if (xs.length < 2) return xs;
  const want = Math.min(100 - (xs.length - 1), Math.max(1, Math.round(share)));
  const rest = xs.filter((_, j) => j !== i), sum = rest.reduce((a, x) => a + x.share, 0) || 1;
  const parts = rest.map((x) => Math.max(1, Math.round((x.share / sum) * (100 - want))));
  parts[parts.indexOf(Math.max(...parts))] += 100 - want - parts.reduce((a, b) => a + b, 0);
  let k = 0;
  return xs.map((x, j) => ({ ...x, share: j === i ? want : parts[k++] }));
}
/** The server's rule list has the owner's own rule and the engine reads it. */
export const ownRuleLive = (caps: Capabilities): boolean => { const m = fieldMap(caps); return !!m.get("rule")?.options?.includes("own_rule") && !!m.get("own_signal")?.live; };

// ---------------------------------------------------------------- the checks

export const CHECKS = ["check_price_min", "check_traded_min", "check_jump_max", "check_average", "check_near_high", "check_rsi_max", "check_rise_6m"];
export const checkOn = (eff: Settings, k: string): boolean => (k === "check_average" ? eff[k] !== "none" && eff[k] != null : k === "check_rise_6m" ? eff[k] === true : eff[k] != null);
export const checksOn = (eff: Settings): number => CHECKS.filter((k) => checkOn(eff, k)).length;
/** How many of `on` checks must pass, as the engine counts (strategies/own_signals.passes): "all but one" of one is that one,
 *  "any 3" of fewer is all of them. */
export const checksNeeded = (eff: Settings, on = checksOn(eff)): number => (eff.checks_needed === "all_but_one" ? Math.max(1, on - 1) : eff.checks_needed === "any_3" ? Math.min(3, on) : on);
/** One change, with the rule it belongs to. The engine reads the checks only with the owner's own rule: the first one set makes
 *  trend momentum that rule, with the same signal, and without checks and other signals it is trend momentum again, unless
 *  the owner's own rule is what is saved (`was`). The 12-1 band ranks by three trends that no signal holds: no check there. */
export function withRule(caps: Capabilities, eff: Settings, vals: Settings, was: unknown = "trend_momentum"): Settings {
  const keys = Object.keys(vals), after: Settings = { ...eff, ...vals };
  if (!ownRuleLive(caps) || !keys.some((k) => CHECKS.includes(k) || k === "rule")) return vals;
  if (isBand(after)) return Object.fromEntries(Object.entries(vals).filter(([k]) => !CHECKS.includes(k)));
  if (after.rule !== "own_rule") return checksOn(after) ? { ...withPicked(eff, picked(eff)), ...vals } : vals;
  const one = picked(after), rest = CHECKS.filter((k) => checkOn(after, k) && !(after.trend_exit === false && after[k] === OWN_TWO[k]));
  if (was !== "trend_momentum" || one.length > 1 || one[0].id !== "trend_90" || rest.length) return vals;
  if (after.trend_exit === false && checksOn(after) === 1) return vals; // one of the two filters switched off: not the built-in rule
  const d = effective(caps, {});
  return { ...vals, ...Object.fromEntries(["own_signal", "own_signal_2", "own_signal_3", "own_weight", "own_weight_2", "own_weight_3", ...CHECKS].map((k) => [k, d[k]])), rule: "trend_momentum" };
}
/** The 12-1 band rule sells by its place only and sizes a stock once; the other rules have a trend exit and even out sizes. */
export const isBand = (eff: Settings): boolean => eff.rule === "mom_12_1_band";
export const TREND_JUMP = 15; // strategies/momentum.MOVE_MAX, over 90 sessions

// ---------------------------------------------------------------- every step in one line

const DAY: Record<string, string> = { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday" };
const cut = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
export function whenWords(eff: Settings): string {
  const day = DAY[String(eff.trade_day)] ?? "Wednesday";
  return eff.schedule === "two_weeks" ? `every second ${day}` : eff.schedule === "monthly" ? "once a month" : eff.schedule === "quarterly" ? "once a quarter" : `every ${day}`;
}
const weakWords = (v: (k: string) => string, eff: Settings): string => {
  const a = eff.market_filter !== false ? `SPY is below its ${eff.market_avg_days}-day average` : null, b = eff.market_fall_pct != null ? `SPY is ${v("market_fall_pct")} below its high` : null;
  return [a, b].filter(Boolean).join(" or ");
};
const WEAK_SHORT: Record<string, string> = { stop_buying: "Stop buying when weak", hold_half: "Hold half when weak", sell_all: "Sell everything when weak" };

export interface Line { short: string; long: string }
/** Each step's setting in a few words (`short`, the rail) and in one sentence (`long`, the review and a saved rule). */
export function lines(caps: Capabilities, eff: Settings, lists: ListRef[] = []): Record<StepId, Line> {
  const m = fieldMap(caps), v = (k: string, x = eff[k]) => { const f = m.get(k); return f ? show(f, x) : ""; };
  const live = (k: string) => !!m.get(k)?.live;
  const u = fromSettings(eff), n = count(u, lists), out = SECTOR_WORDS.filter(([c]) => !u.sectors.includes(c)).map(([, w]) => w);
  const list = lists.find((l) => l.id === u.listId);
  const which = u.mode === "sp500" ? "the S&P 500" : u.mode === "picked" ? "picked one by one" : u.mode === "list" ? list?.name ?? "my list"
    : out.length <= 2 ? `the S&P 500 without ${out.join(" and ")}` : u.sectors.length <= 3 ? u.sectors.map(sectorName).join(", ") : `${u.sectors.length} of 11 sectors`;
  const known = u.mode !== "list" || !!list;
  const never = u.exclude.length ? `, never ${u.exclude.slice(0, 3).join(", ")}${u.exclude.length > 3 ? ` and ${u.exclude.length - 3} more` : ""}` : "";
  const sig = picked(eff), on = checksOn(eff);
  const must = checksNeeded(eff, on), need = must === on ? "all must pass" : eff.checks_needed === "any_3" ? "any 3 must pass" : "all but one must pass";
  const weak = weakWords(v, eff), wait = Number(eff.market_wait_days) || 1;
  const then: Record<string, string> = { stop_buying: "Stops buying", hold_half: "Cuts to half", sell_all: "Sells everything" };
  const newN = eff.new_names_max == null ? "" : `, at most ${v("new_names_max")} new at a time`;
  const by = eff.size_by === "same" ? "the same for each" : eff.size_by === "score" ? "more of the best" : "less of jumpy ones";
  const stops = [eff.stop_loss_pct != null && `${v("stop_loss_pct")} below what you paid`, eff.stop_swings != null && `${v("stop_swings").replace("×", "")} normal days' moves below what you paid`,
    eff.trailing_stop_pct != null && `${v("trailing_stop_pct")} below its high`, eff.break_even_pct != null && `back at what you paid after a ${v("break_even_pct")} gain`].filter((x): x is string => !!x);
  const stopsShort = [eff.stop_loss_pct != null && `${v("stop_loss_pct")} below`, eff.stop_swings != null && `${v("stop_swings")} swings`, eff.trailing_stop_pct != null && `${v("trailing_stop_pct")} trailing`, eff.break_even_pct != null && `no loss after ${v("break_even_pct")} up`].filter(Boolean).join(", ");
  const halfStop = eff.stop_sell_part === "half";
  const part = eff.profit_sell_part === "half" ? "half " : eff.profit_sell_part === "third" ? "a third " : "";
  const sells = [eff.take_profit_pct != null && `${part}at ${v("take_profit_pct")} up`, `when it leaves the best ${v("exit_top_pct")}${eff.min_hold_days != null ? `, not before ${plural(Number(eff.min_hold_days), "trading day")}` : ""}`, ...(eff.trend_exit !== false && !isBand(eff) ? [`when it falls below its ${eff.trend_exit_days}-day average`, `when it moves more than ${TREND_JUMP}% in one day`] : []),
    eff.max_hold_days != null && `after ${plural(Number(eff.max_hold_days), "trading day")}`].filter((x): x is string => !!x);
  const pauses = [eff.daily_loss_pct != null && `${v("daily_loss_pct")} lost in a day`, eff.week_loss_pct != null && `${v("week_loss_pct")} in a week`, eff.month_loss_pct != null && `${v("month_loss_pct")} in a month`, eff.losing_sales_max != null && `${v("losing_sales_max")} losing sales in a row`].filter((x): x is string => !!x);
  const gone = netsOff(caps, eff), off = gone.filter((k) => STEPS[9].keys.includes(k)).length, far = gone.filter((k) => !STEPS[9].keys.includes(k)).map((k) => { const f = m.get(k); return f ? label(f) : k; });
  const nets = [off && `${off} switched off`, far.length && `${far.length} off on other steps`].filter(Boolean).join(", ");
  const years = eff.test_years === "2" ? "2 years" : eff.test_years === "5" ? "5 years" : "all years", tests = eff.test_on_past_prices !== false;
  const lf = m.get("level"), level = lf ? show(lf, eff.level) : "";
  const or = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} or ${xs.at(-1)}`);
  return {
    stocks: { short: known ? `${n}${u.mode === "sp500" ? "" : u.mode === "sectors" && out.length <= 2 ? `, without ${out.join(", ")}` : `, ${which}`}` : cut(which), long: `${known ? `${stocksWord(n)}: ` : ""}${known ? which : cut(which)}${never}` },
    signals: { short: sig.length === 1 ? signalOf(sig[0].id).title : `${sig.length} signals, weighted`, long: sig.length === 1 ? signalOf(sig[0].id).title : cut(sig.map((s) => `${s === sig[0] ? signalOf(s.id).title : signalOf(s.id).title.toLowerCase()} ${s.share}%`).join(", ")) },
    checks: { short: on ? `${on} on${on === 1 ? "" : `, ${need}`}` : "None of your own", long: on ? `${plural(on, "check")} on, ${on === 1 ? "it must pass" : need}` : "None of your own. The safety filters always stay on" },
    market: { short: weak ? WEAK_SHORT[String(eff.market_action)] ?? WEAK_SHORT.stop_buying : "Buys whatever happens", long: weak ? `${then[String(eff.market_action)] ?? then.stop_buying} when ${weak}${wait > 1 ? ` for ${wait} days` : ""}` : "Buys whatever the market does" },
    buying: { short: `Best ${v("enter_top_pct")}, ${whenWords(eff)}`, long: `From the best ${v("enter_top_pct")}, ${whenWords(eff)}${newN}` },
    size: { short: `Up to ${plural(Number(eff.max_names) || 0, "stock")}`, long: `${level ? `${level}: up` : "Up"} to ${plural(Number(eff.max_names) || 0, "stock")}, ${by}, ${v("max_exposure_pct", capBeside(Number(eff.max_exposure_pct ?? 100), eff.min_cash_pct))} in stocks at most` },
    stop: { short: stopsShort ? cut(`${stopsShort}${halfStop ? ", sells half" : ""}`) : "Off", long: !stops.length ? "No stop loss" : halfStop ? `Half of it ${or(stops)}. The rest at the next stop` : cut(or(stops)) },
    profit: { short: eff.take_profit_pct != null ? `${cut(`${part}at`)} ${v("take_profit_pct")} up` : "By the ranking", long: cut(or(sells)) },
    loss: { short: [eff.daily_loss_pct != null && `${v("daily_loss_pct")} a day`, eff.week_loss_pct != null && `${v("week_loss_pct")} a week`, eff.month_loss_pct != null && `${v("month_loss_pct")} a month`,
      eff.losing_sales_max != null && `${v("losing_sales_max")} losing sales`, eff.run_end_pct != null && `${v("run_end_pct")} in all`].filter(Boolean).join(", ") || "Off",
      long: `${pauses.length ? `No buys after ${or(pauses)}. ` : ""}${eff.run_end_pct != null ? `Run ends at ${v("run_end_pct")}` : "The run never ends by itself"}` },
    nets: { short: nets || "All on", long: nets ? `${nets}${far.length ? `: ${far.join(", ")}` : ""}` : "All on" },
    test: { short: !tests ? "No test" : live("test_years") ? `${years}, ${eff.test_costs} costs` : "On past prices", long: !tests ? "Not tested on past prices" : live("test_years") ? `On ${years} of past prices, ${eff.test_costs} costs` : "On past prices, after you save" },
    review: { short: "Name and save", long: "" },
  };
}

// ---------------------------------------------------------------- where a rule starts

/** An old rule card (decision 25) as settings of the builder. Its "buy from the top N of the list" becomes at most N
 *  stocks from the same share of the S&P 500; M (keep) likewise. */
export function fromCard(f: RuleFields): Settings {
  const pct = (n: number) => Math.min(100, Math.max(5, Math.round((n / 500) * 100)));
  const enter = f.universe === "list" ? 50 : Math.min(50, pct(f.enterN));
  const sig = f.signals.filter(isSignal).slice(0, 2), share = sig.length === 2 ? 50 : 100;
  return {
    ...(sig.length ? withPicked({ rule: "own_rule" }, sig.map((id) => ({ id, share }))) : {}),
    max_names: f.enterN, enter_top_pct: enter, exit_top_pct: Math.max(enter, f.universe === "list" ? 100 : pct(f.stayM)),
    schedule: f.cadence, ...(f.cadence === "weekly" ? { trade_day: (["tue", "wed", "thu", "fri", "mon"] as const)[f.weekday - 1] } : {}), market_filter: f.filter === "index_trend",
    ...(f.universe === "list" && f.listId !== null ? { universe: "list", universe_list_id: f.listId } : {}),
  };
}
/** "Sell if one drops 8%", "trailing stop 12%", "take profit at 25%": the owner's own figures, read from their own words
 *  by this pattern and by nothing else (no language model sets a stop or an exit). */
export function exitsFromWords(text: string): Settings {
  return Object.assign({}, ...clauses(text).map((x) => exitsOf(x).set)) as Settings;
}
/** "8 percent" and "8 per cent" are 8%. */
const signs = (text: string) => text.replace(/(\d)\s*(?:per\s?cents?|pct)\b/gi, "$1%");
const clauses = (text: string) => signs(text).split(/[,;.]\s+|\s+and\s+(?=sell|take profit|stop|a trailing|trailing)/i);
/** Words that make a figure mean something else than "sell this stock when it moved this far": then it is not read. */
const OTHER = /\b(never|not|no|without|top|best|bottom|rank\w*|list|sector|rsi|average|less than|buy|volume|volatility|score|earnings|sales|under|don['’]?t|won['’]?t|unless|half|third|quarter|part|some of|market|index|s&p|spy|pot|portfolio|everything|all of|day|days|week|weeks|month|months|year|years)\b/i;
/** `rest`: the clause without the words that were read. */
function exitsOf(text: string): { set: Settings; rest: string } {
  if (OTHER.test(text) || (text.match(/%/g) ?? []).length > 1) return { set: {}, rest: text };
  const N = String.raw`\s*(?:by|of|at|to|:|is)?\s*(?:more than|over|at least|about|around)?\s*(\d+(?:[.,]\d+)?)\s*%`;
  let from = text.length, to = 0; // one figure a clause: every pattern that matches stands around it
  const n = (r: string) => { const m = new RegExp(r, "i").exec(text); if (m) { from = Math.min(from, m.index); to = Math.max(to, m.index + m[0].length); } const x = m ? Number(m[1].replace(",", ".")) : NaN; return Number.isFinite(x) ? x : null; };
  const trail = n(String.raw`\btrailing(?: stop)?(?: loss)?${N}`) ?? n(String.raw`(\d+(?:[.,]\d+)?)\s*%\s*(?:below|from|off)\s+(?:its|their|the|a)\s+(?:\w+\s+)?(?:high|highest|peak)\b`);
  const stop = n(String.raw`\b(?:stop loss|stop|sell\b[^.]{0,40}?\b(?:drop|fall|lose)s?(?: down)?|sell\b[^.]{0,40}?\bdown)${N}`);
  const gain = n(String.raw`\b(?:take profit|sell\b[^.]{0,40}?\b(?:rise|gain|climb)s?|sell\b[^.]{0,40}?\bup)${N}`);
  const set: Settings = { ...(trail !== null && trail >= 1 && trail <= 50 ? { trailing_stop_pct: trail } : {}), ...(stop !== null && stop >= 1 && stop <= 50 && stop !== trail ? { stop_loss_pct: stop } : {}),
    ...(gain !== null && gain >= 2 && gain <= 500 ? { take_profit_pct: gain } : {}) };
  return { set, rest: Object.keys(set).length ? around(text, from, to) : text };
}
/** A clause without the exit found in it: "sell when it is" in front of it, "below what I paid" behind it and the joining words
 *  go too, everything else stays for the drafter. */
function around(text: string, from: number, to: number): string {
  const JOIN = String.raw`(?:with|and|but|then|plus|using|or|if|when|once|a|an|the|my|set|put|use|it|one|please)`;
  const front = text.slice(0, from).replace(/\bsell\b[^,;.]*$/i, "").replace(new RegExp(String.raw`(?:(?:^|\s+)${JOIN})+\s*$`, "i"), "");
  const back = text.slice(to).replace(/^\s*(?:(?:below|above|from|off)\s+(?:(?:its|their|the|a|what|my|i|you|highest|buying|entry|purchase)\s+)*(?:high|highest|peak|paid|price|cost|entry)\b|(?:down|up|gain|profit|loss)\b)/i, "").replace(new RegExp(String.raw`^(?:\s+${JOIN}(?=\s|$))+`, "i"), "");
  return `${front} ${back}`.replace(/\s+/g, " ").trim();
}
/** The idea without the owner's own stops and gains: the drafter knows no such field and would refuse the whole sentence. */
export const withoutExits = (text: string): string => clauses(text).map((x) => exitsOf(x).rest).filter((x) => /[a-z0-9]/i.test(x)).join(", ").replace(/[\s,.;]+$/, "").trim();
/** The periods that name a signal or the market filter: the drafter reads those. */
const PERIOD = /^(?:(?:90|100|200)[\s-]*days?|(?:12|6)[\s-]*months?|52[\s-]*weeks?)$/i;
/** The owner's figures that an idea does not set: how many stocks, and every other number that was not read as a stop or a gain.
 *  A size is never taken from a sentence, so the page says which figure is still to be set by hand. `card`: the drafter's
 *  count, for a number written as a word. */
export function figuresLeft(rest: string, card?: number): string[] {
  const said = /\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|forty|fifty)\b/i.test(rest), text = signs(rest).replace(/\bs\s*&?\s*p\s*500\b/gi, "");
  const hit = /\b(?:top|best|hold|holds|keep|own|buy|up to|at most)\s+(?:only\s+)?(?:the\s+)?(?:top\s+|best\s+)?(\d{1,3})\b(?!\s*%|[.,]\d|[- ]*(?:day|week|month|year))/i.exec(text)
    ?? /\b(\d{1,3})\s+(?:[a-z-]+\s+){0,3}?(?:stocks|names|companies|shares|holdings|positions)\b/i.exec(text);
  const count = hit?.[1] ?? (said ? card : undefined), others = hit ? text.replace(hit[0], hit[0].replace(hit[1], "")) : text;
  const left = [...others.matchAll(/(\b(?:after|every|within|at least|at most|(?:hold|keep)\w*(?:\s+\w+)?\s+for)\s+)?((?:\$\s?)?\b\d+(?:[.,]\d+)*(?:\s*%|[\s-]*(?:trading\s+)?(?:day|week|month|year)s?\b)?)/gi)].filter((m) => m[1] || !PERIOD.test(m[2])).map((m) => m[2].replace(/\s*%/, "%"));
  return [...new Set([...(count !== undefined ? [`how many stocks (${count})`] : []), ...left])];
}
/** Only what this server's engine reads: a start never carries a setting that a save would drop in silence. */
export function readable(caps: Capabilities, s: Settings): Settings {
  const m = fieldMap(caps);
  return Object.fromEntries(Object.entries(s).filter(([k, v]) => inUse(m, k, v)));
}

export const LIST_WORD = "your stock list";
/** What `readable` leaves out, in words, so that no start loses a setting in silence. */
export function dropped(caps: Capabilities, s: Settings): string[] {
  const m = fieldMap(caps), kept = readable(caps, s), now = effective(caps, kept), before = new Set(picked(now).map((x) => x.id)), out: string[] = [];
  const own = s.rule === "own_rule" && kept.rule !== "own_rule";
  if (s.rule === "own_rule") for (const x of picked(s)) if (!before.has(x.id)) out.push(`signal "${signalOf(x.id).title}"`);
  for (const [k, v] of Object.entries(s)) {
    if (k in kept || (own && k === "rule") || (k.startsWith("own_") && (k !== "own_score" || kept.rule !== "own_rule")) || same(v, now[k])) continue;
    const f = m.get(k);
    out.push(k.startsWith("universe") ? LIST_WORD : f ? `${label(f).toLowerCase()} ${show(f, v)}` : k.replace(/_/g, " "));
  }
  return [...new Set(out)];
}

/** "Calm risers": a name for a rule nobody named. */
export function autoName(eff: Settings): string {
  const W: Record<SignalKey, string> = { trend_90: "Steady risers", mom_12_1: "Year leaders", mom_6_1: "Half-year leaders", beats_market: "Market beaters", near_high: "Near the high",
    above_avg_100: "Above average", dip_in_trend: "Dips", calm: "Calm stocks", low_beta: "Quiet movers", busy: "Busy stocks" };
  const s = picked(eff), first = W[s[0].id];
  return s.length > 1 && s.some((x) => x.id === "calm") && s[0].id !== "calm" ? `Calm ${first.toLowerCase()}` : first;
}
