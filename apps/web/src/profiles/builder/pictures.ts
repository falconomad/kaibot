// The figures behind the builder's pictures and sentences: a made-up price, where the owner's own settings sell in it, and
// the bars. Pure; each app draws them (Pics.tsx, the phone's builder/Pics.tsx).
import { money } from "../../lib/fmt";
import type { Capabilities, Settings } from "../custom/contract";
import { fieldMap, levelOf, onValue } from "../custom/model";
import { count, fromSettings, type ListRef } from "../custom/universe";
import { topOf } from "./example";
import { CHECKS, checkOn, checksNeeded, checksOn } from "./model";

export const n = (v: unknown) => (typeof v === "number" ? v : null);
export const linePath = (xs: number[], x: (i: number) => number, y: (v: number) => number) => "M" + xs.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" L");
const usd = (v: number) => `$${Math.round(v * 100) / 100}`;

export interface PriceLine { v: number; text: string; tone: "loss" | "gain" | "warn"; above?: boolean }
export interface PriceStory { say: string; prices: number[]; sold: number; lines: PriceLine[]; trail: number[] | null }
export const PRICE_BOX = { w: 640, h: 220 } as const;
/** Where every price of a made-up line stands in the picture. */
export function priceScale(s: PriceStory) {
  const { w, h } = PRICE_BOX, all = [...s.prices, ...s.lines.map((l) => l.v), ...(s.trail ?? []), 100], lo = Math.min(...all) - 4, hi = Math.max(...all) + 4;
  return { y: (v: number) => 12 + ((hi - v) * (h - 30)) / (hi - lo), x: (i: number) => 8 + (i * (w - 16)) / (s.prices.length - 1) };
}

export const RISE_FALL = [100, 102, 101, 104, 107, 106, 110, 114, 112, 117, 121, 119, 124, 128, 125, 121, 116, 112, 108, 103, 97, 92, 88, 84];
/** Where the owner's stops sell in a made-up rise and fall. A stop looks at each closing price, as the engine does. */
export function stopStory(eff: Settings): PriceStory & { stop: number | null } {
  const swing = 2; // a normal day's move of the made-up stock, in %
  const stop = n(eff.stop_loss_pct) !== null ? 100 - n(eff.stop_loss_pct)! : n(eff.stop_swings) !== null ? 100 - n(eff.stop_swings)! * swing : null;
  const tr = n(eff.trailing_stop_pct), be = n(eff.break_even_pct);
  let top = 100, sold = -1, why = "";
  const trail: number[] = [];
  RISE_FALL.forEach((p, i) => {
    top = Math.max(top, p);
    if (tr !== null) trail.push(top * (1 - tr / 100));
    if (sold >= 0 || i === 0) return;
    const hit = stop !== null && p <= stop ? "The stop loss" : tr !== null && p <= top * (1 - tr / 100) ? "The trailing stop" : be !== null && top >= 100 + be && p <= 100 ? "No loss after a gain" : "";
    if (hit) { sold = i; why = hit; }
  });
  return { prices: RISE_FALL, sold, stop, trail: tr === null ? null : trail, lines: stop === null ? [] : [{ v: stop, text: `stop loss ${usd(stop)}`, tone: "loss" }],
    say: sold >= 0 ? `Bought at $100. ${why} sells ${eff.stop_sell_part === "half" ? "half of it" : "it"} at about ${usd(RISE_FALL[sold])}${eff.stop_sell_part === "half" ? ", the rest at the next stop" : ""}.` : stop === null && tr === null && be === null ? "Nothing sells it on the way down but the rule's ranking." : "In this made-up fall no stop is touched." };
}

const RISE = [100, 99, 102, 104, 103, 107, 110, 108, 113, 116, 114, 119, 122, 121, 125, 127, 124, 128, 131, 129, 133];
export function profitStory(eff: Settings): PriceStory {
  const g = n(eff.take_profit_pct), part = eff.profit_sell_part === "half" ? "Half of it" : eff.profit_sell_part === "third" ? "A third of it" : "It";
  // the made-up rise reaches the owner's own figure: it is stretched, so the line is always on the picture
  const k = g === null ? 1 : g / 25, prices = RISE.map((p) => 100 + (p - 100) * k), sold = g === null ? -1 : prices.findIndex((p) => p >= 100 + g - 1e-9);
  return { prices, sold, trail: null, lines: g === null ? [] : [{ v: 100 + g, text: `take profit ${usd(100 + g)}`, tone: "gain", above: true }],
    say: g === null ? "No take profit: a stock runs on until the rule no longer likes it." : `Bought at $100. ${part} is sold at about ${usd(100 + g)}${part === "It" ? "." : ", the rest runs on."}` };
}

const SPY = [60, 64, 62, 68, 72, 70, 76, 80, 78, 84, 82, 74, 66, 60, 64, 56, 52, 58, 62, 68, 72, 78, 82, 88, 92, 90, 96], AVG = [56, 58, 60, 62, 64, 66, 68, 70, 72, 73, 74, 74, 74, 73, 72, 71, 70, 69, 68, 68, 68, 69, 70, 71, 73, 75, 77];
/** The market below its average for a while: the two lines and where the weak stretch lies. */
export const MARKET = (() => {
  const w = 640, h = 150, y = (v: number) => 6 + ((100 - v) * (h - 38)) / 52, x = (i: number) => 4 + (i * (w - 8)) / (SPY.length - 1);
  return { w, h, spy: linePath(SPY, x, y), avg: linePath(AVG, x, y), weak: { from: x(11), to: x(19), y: h - 22 } };
})();

const wave = (a: number, b: number, s: number) => Array.from({ length: 48 }, (_, i) => 30 + i * a + 8 * Math.sin(i * 0.55 + s) + b * Math.sin(i * 1.7 + s) - 16 * Math.exp(-(((i - 27) / 4) ** 2)));
/** The made-up test: the rule beside the S&P 500 fund. */
export const CURVE = (() => {
  const w = 640, h = 170, y = (v: number) => h - 10 - ((v - 20) * (h - 20)) / 110, x = (i: number) => 4 + (i * (w - 8)) / 47;
  return { w, h, spy: linePath(wave(1.35, 2.5, 2), x, y), rule: linePath(wave(1.75, 2, 0), x, y) };
})();

/** Every stock from best to worst: where it buys, where it still keeps (shares of 1), and that in words. */
export function band(eff: Settings, of: number) {
  const enter = n(eff.enter_top_pct) ?? 20, exit = Math.max(enter, n(eff.exit_top_pct) ?? 20);
  return { enter: enter / 100, exit: exit / 100, say: `About ${topOf(enter, of)} of ${of} are good enough to buy.` };
}

export interface BarRow { name: string; value: string; share: number; tone: string }
/** The pot at most: in stocks, one sector, one stock, cash. Cash aside: the owner's share, and never under the 3% reserve for costs (risk/portfolio.py place_share, _guards). */
export function potRows(eff: Settings): BarRow[] {
  const cash = Math.max(3, n(eff.min_cash_pct) ?? 0), inv = Math.min(n(eff.max_exposure_pct) ?? 60, 100 - cash);
  const cap = (v: unknown) => Math.min(n(v) ?? inv, inv), w = (v: number) => `${Math.round(v * 10) / 10}%`;
  return [{ name: "In stocks", value: w(inv), share: inv, tone: "a" }, { name: "One sector", value: w(cap(eff.max_sector_pct)), share: cap(eff.max_sector_pct), tone: "b" },
    { name: "One stock", value: w(cap(eff.max_name_pct)), share: cap(eff.max_name_pct), tone: "c" }, { name: "Cash aside", value: w(cash), share: cash, tone: "d" }];
}

/** The stocks the rule may buy from; a list whose size is not known yet counts as the S&P 500's 500 in the examples. */
export const many = (eff: Settings, lists: ListRef[]) => count(fromSettings(eff), lists) || 500;
/** A made-up share of stocks that pass each check, only for the example bars. */
const PASS: Record<string, number> = { check_price_min: 0.98, check_traded_min: 0.94, check_jump_max: 0.96, check_average: 0.72, check_near_high: 0.86, check_rsi_max: 0.95, check_rise_6m: 0.68 };
/** What the checks leave of the stocks (example numbers). */
export function checkRows(eff: Settings, of: number): BarRow[] {
  const one = CHECKS.filter((k) => checkOn(eff, k)).reduce((p, k) => p * PASS[k], 1);
  const pass = checksNeeded(eff) === checksOn(eff) ? one : Math.min(1, one * (eff.checks_needed === "any_3" ? 1.6 : 1.25)), left = Math.round(of * pass), buy = topOf(eff.enter_top_pct ?? 20, left);
  return [{ name: "In your stocks", value: String(of), share: 100, tone: "h" }, { name: "Pass the checks", value: String(left), share: (left / of) * 100, tone: "h" }, { name: "Good enough to buy", value: String(buy), share: (buy / of) * 100, tone: "h" }];
}

const POT = 100_000;
/** What each loss limit means with a $100,000 pot; a limit that is off has no row. */
export function lossRows(eff: Settings): { name: string; value: string; tone: "gain" | "warn" | "loss" }[] {
  const at = (k: string) => (typeof eff[k] === "number" ? money(POT * (1 - (eff[k] as number) / 100)) : null);
  return ([["Peak", money(POT), "gain"], ["No buys today", at("daily_loss_pct"), "warn"], ["No buys this week", at("week_loss_pct"), "warn"], ["No buys this month", at("month_loss_pct"), "warn"], ["Run ends", at("run_end_pct"), "loss"]] as const)
    .flatMap(([name, value, tone]) => (value === null ? [] : [{ name, value, tone }]));
}

export const STOP_KINDS = [{ value: "fixed", label: "A fixed %" }, { value: "swings", label: "By its own swings" }];
export type StopKind = "fixed" | "swings";
/** The stop loss is one of two settings, or off: the settings of each choice, starting at the value it had or its safe start. */
export function stopAs(caps: Capabilities, eff: Settings, kind: StopKind | null): Settings {
  const m = fieldMap(caps), lv = levelOf(eff), of = (k: string) => eff[k] ?? onValue(m.get(k)!, lv);
  return { stop_loss_pct: kind === "fixed" ? of("stop_loss_pct") : null, stop_swings: kind === "swings" ? of("stop_swings") : null };
}
/** "Wait to be sure": 1, 3 or 5 days, and the owner's own number when it is another one. */
export const waitOptions = (eff: Settings) => { const w = Number(eff.market_wait_days) || 1; return [...new Set([1, 3, 5, w])].sort((a, b) => a - b).map((d) => ({ value: d, label: `${d} day${d === 1 ? "" : "s"}` })); };
