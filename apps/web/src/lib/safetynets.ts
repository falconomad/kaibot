// Decision 31 / docs/design/profiles_v1.md section 2: every setting and safety net of a run, in the seven groups the
// owner approved, in plain words. ONE source for the kaibo default sheet, Guided's and Flexible's "everything else",
// the Custom dashboard's rows and the "Safety nets off" badge's list, so they all say the same thing. The level's
// figures come from BOOK_LEVELS (lib/model.ts); nothing here invents a number. Pure: safetynets.test.ts.
import { NAME } from "../brand/brand";
import type { Level } from "./api";
import { BOOK_LEVELS, LEVELS } from "./model";

export type GroupId = "stocks" | "buys" | "sells" | "limits" | "nets";

export interface NetRow {
  /** the setting's key in the profiles API (kb_profile_capabilities), for the badge and the Custom controls */
  key: string;
  name: string;
  sentence: string;
  /** kaibo default's value at this level, as the sheet shows it */
  value: (level: Level) => string;
  /** one of the shields on a picker card: the market filter and every net (is_net, 0103) that does something now */
  shield: boolean;
  /** what switching it off risks, in one sentence (nets and off-able limits) */
  risk?: string;
  /** a net that does nothing for the rules that can run now, and why: shown in the lists, never counted as on */
  unused?: string;
  /** acts for the main run only (Backup guard, Last-resort stop) */
  mainOnly?: boolean;
  /** what a row the owner can set says while it is off */
  offSentence?: string;
}

export interface NetGroup { id: GroupId; title: string; rows: NetRow[] }

const pct = (n: number) => `${n}%`;
const fixed = (s: string) => () => s;

export const GROUPS: NetGroup[] = [
  { id: "stocks", title: "Which stocks", rows: [
    { key: "universe", name: "Which stocks", sentence: "The S&P 500 as it is each day.", value: fixed("about 500 stocks"), shield: false },
  ] },
  { id: "buys", title: "How it buys", rows: [
    { key: "rule", name: "The rule", sentence: "Trend momentum: buys the stocks that have risen most steadily, holds them for weeks.", value: fixed("Trend momentum"), shield: false },
    { key: "max_names", name: "How many stocks at most", sentence: "It buys nothing new while it holds this many. A lower number sells nothing by itself.", value: (l) => String(BOOK_LEVELS[l].names), shield: false },
    { key: "atr_risk_pct", name: "Risk per stock", sentence: "The most one ordinary day of a stock may move the pot.", value: fixed("0.1% of the pot"), shield: false },
    { key: "schedule", name: "How often it decides", sentence: "Once a week, after the close.", value: fixed("weekly"), shield: false },
    { key: "market_filter", name: "Market filter", sentence: "Buys only while SPY is above its 200-day average.", value: fixed("on"), shield: true,
      offSentence: `Off: ${NAME} keeps buying while SPY is below its 200-day average.`,
      risk: `Without it, ${NAME} keeps buying while SPY is below its 200-day average, as in the falls of 2008 and 2022.` },
  ] },
  { id: "sells", title: "When it sells", rows: [
    { key: "exit_top_pct", name: "Leaves the top", sentence: "Sells a stock when it drops out of the top of the list.", value: fixed("top band"), shield: false },
    { key: "trend_exit", name: "Trend breaks", sentence: "Sells a stock when its own trend turns down.", value: fixed("on"), shield: true,
      risk: "Without it, a stock whose trend has turned down is kept until it leaves the top of the list." },
    { key: "run_end_pct", name: "Run end", sentence: `If the pot falls this far below its peak, ${NAME} sells everything and ends the run.`,
      value: (l) => `${BOOK_LEVELS[l].endPct}% below peak`, shield: true,
      risk: "Without the run end, a 1987-style day could cost about a third of the pot." },
  ] },
  { id: "limits", title: "Limits", rows: [
    { key: "max_exposure_pct", name: "In stocks overall", sentence: "Up to this share of the pot is invested.", value: (l) => pct(BOOK_LEVELS[l].capPct), shield: false },
    { key: "max_name_pct", name: "One stock", sentence: "No stock above this share of the pot.", value: (l) => pct(BOOK_LEVELS[l].namePct), shield: true,
      risk: "Without it, one stock can grow to most of the pot, and its fall is the pot's fall." },
    { key: "max_sector_pct", name: "One sector", sentence: "No buy takes a sector above this share of the pot. What is already held stays.", value: (l) => pct(BOOK_LEVELS[l].sectorPct), shield: true,
      risk: "Without it, the pot can sit in one sector and fall with it." },
    { key: "min_cash_pct", name: "Cash aside", sentence: "Kept in cash when it buys. Never less than 3%, for costs.", value: (l) => `${Math.max(3, BOOK_LEVELS[l].cashPct)}%`, shield: true,
      risk: "Without it, only 3% is kept back for costs and price moves between the decision and the fill." },
    { key: "max_gap_loss_pct", name: "Overnight gap test", sentence: "Buys less, or not at all, when all stocks falling 10% or more overnight would cost more than this share of the pot.", value: fixed("15%"), shield: true,
      risk: `Without it, ${NAME} buys stocks whose overnight gap could hurt the pot badly.` },
    { key: "daily_loss_pct", name: "Daily loss cap", sentence: `After a day this bad, ${NAME} stops buying until the next day. It does not sell.`, value: (l) => pct(LEVELS[l].stop), shield: true,
      risk: `Without it, ${NAME} keeps buying on a very bad day; only the run end stops it.` },
    { key: "pass_cap", name: "Orders per pass", sentence: "A backstop: at most this many orders in one decision.", value: fixed("120"), shield: true,
      risk: "Without it, a fault could send any number of orders in one decision." },
  ] },
  { id: "nets", title: "Safety nets", rows: [
    { key: "net_failsafe_stops", name: "Emergency stops", // failsafe.wants_stop and migration 0094 (#1539): a rule pre-registered without stop orders gets no emergency stop
      sentence: `If ${NAME} goes quiet, a stop order goes under stocks whose rule was tested with stop orders. The standard rule was not: it sells by its list, so its stocks get none.`,
      value: fixed("not used"), shield: false, unused: "This rule uses no stops", risk: `A rule with stop orders would have nothing under its stocks while ${NAME} is quiet.` },
    { key: "net_watchdog", name: "Backup guard", sentence: `A separate process watches ${NAME} and acts if it goes quiet.`, value: fixed("on"), shield: true, mainOnly: true,
      risk: `Nobody acts if ${NAME} freezes during the day until the last-resort stop, a few minutes later.` },
    { key: "net_deadman", name: "Last-resort stop", sentence: `If ${NAME} has not checked in for 3 minutes, the database acts, even with the Mac off.`, value: fixed("on"), shield: true, mainOnly: true,
      risk: "A Mac that sleeps through the close leaves the run unwatched overnight." },
    { key: "net_auto_halts", name: "Automatic halts", sentence: `${NAME} stops buying when a check fails: bad data, a stock split, a broken limit.`, value: fixed("on"), shield: true,
      risk: `${NAME} can buy on bad data, such as a price that missed a split.` },
    { key: "preopen_review", name: "Show me first", sentence: "Before the open, you see the plan and can stop it.", value: fixed("as today"), shield: false },
  ] },
];

/** Group 6: never switchable, in any profile, Custom included. */
export const ALWAYS_ON = ["Paper only", `One ${NAME} at a time`, "Records checked against the broker", "Clock check",
  "Prices as they were known then", "No AI sets price, size, stop or exit", "Long only, no borrowing", "Every change logged",
  "Your Stop and sell button"];

export const ROWS: NetRow[] = GROUPS.flatMap((g) => g.rows);
/** The shields of a picker card, the same set the Custom wizard pins (custom/NetPin.tsx): the market filter and every
 *  net that is at work. Words that say the number read SHIELDS.length, so they cannot drift from the list. */
export const SHIELDS = ROWS.filter((r) => r.shield);

/** The row of a setting key, or null for a key this dashboard does not know. */
export const rowOf = (key: string): NetRow | null => ROWS.find((r) => r.key === key) ?? null;

/** The names of the nets that are off, in the groups' order; an unknown key is shown as "another setting". */
export function netsOffNames(keys: readonly string[]): string[] {
  const known = ROWS.filter((r) => keys.includes(r.key)).map((r) => r.name);
  const unknown = keys.filter((k) => !rowOf(k)).length;
  return unknown ? [...known, unknown === 1 ? "another setting" : `${unknown} other settings`] : known;
}
