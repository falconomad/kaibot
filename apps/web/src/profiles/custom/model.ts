// The Custom profile's settings as the wizard and the dashboard read them (#1913, decision 31, profiles_v1.md 3.5-3.6,
// 3.9). Pure: no React, no network. The server's capability list (kb_profile_capabilities) is the registry; the words
// on screen are the approved prototype's (profiles_v1.md section 2), with the server's own label, help and warning as
// the fallback for a setting the prototype does not name.
import type { Capabilities, Json, Level, ProfileField, Settings } from "./contract";
import { NAME } from "../../brand/brand";
import { LEVELS } from "../../lib/model";
import { rowOf } from "../../lib/safetynets";
import { said } from "../../lib/writes";
import { AFFIX, BUILDER_WORDS, STARTS } from "../builder/fields";

export type GroupId = "stocks" | "buys" | "sells" | "limits" | "nets";
export interface Group { id: GroupId; title: string; step: string; keys: string[] }

/** The seven groups of profiles_v1.md section 2 (the pot and the name are asked at Review; "Always on" is drawn apart).
 *  The same order in the wizard's steps and the dashboard's rail and accordions. */
export const GROUPS: Group[] = [
  { id: "stocks", title: "Which stocks", step: "Stocks", keys: ["universe"] },
  { id: "buys", title: "How it buys", step: "Rule", keys: ["rule", "max_names", "enter_top_pct", "atr_risk_pct", "schedule", "market_filter"] },
  { id: "sells", title: "When it sells", step: "When to sell", keys: ["exit_top_pct", "trend_exit", "run_end_pct"] },
  { id: "limits", title: "Limits", step: "Limits",
    keys: ["level", "max_exposure_pct", "max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct", "daily_loss_pct", "pass_cap"] },
  { id: "nets", title: "Safety nets", step: "Safety nets", keys: ["net_failsafe_stops", "net_watchdog", "net_deadman", "net_auto_halts", "preopen_review"] },
];
export const STEPS = [...GROUPS.map((g) => g.step), "Review"];

export interface Words { label: string; sentence?: string; risk?: string; options?: Record<string, { label: string; sentence?: string }> }

/** profiles_v1.md section 2 and the prototype's step and dashboard screens (Wiz1-Wiz6, CustomDash). */
export const WORDS: Record<string, Words> = {
  universe: { label: "Which stocks", sentence: "Pick the whole S&P 500, some sectors, one of your lists, or stocks one by one. Safety filters stay on: tradable, enough volume, $5 or more, enough history." },
  rule: { label: "The rule", options: {
    trend_momentum: { label: "Trend momentum", sentence: "Buys the stocks that have risen most steadily; holds them for weeks." },
    mom_12_1_band: { label: "12-1 momentum band", sentence: "The best 12-month risers, skipping the last month." },
    own_rule: { label: "Your own signals", sentence: "Ranks the stocks by the signals you pick." } } },
  max_names: { label: "How many stocks at most", sentence: "It never holds more than this many." },
  enter_top_pct: { label: "Buy from the top", sentence: "Buys only stocks in this top share of the list." },
  atr_risk_pct: { label: "Risk per stock", sentence: "The most one ordinary day of a stock may move the pot. It is not the size of a holding." },
  schedule: { label: "How often it decides", options: { weekly: { label: "Weekly" }, two_weeks: { label: "2 weeks" }, monthly: { label: "Monthly" }, quarterly: { label: "Quarterly" } } },
  market_filter: { label: "Market filter", sentence: "Buys only while SPY is above its 200-day average.",
    risk: `Without it, ${NAME} keeps buying while SPY is below its 200-day average, as in the falls of 2008 and 2022.` },
  exit_top_pct: { label: "Leaves the top", sentence: "Sells a stock when it drops out of this top share of the list." },
  trend_exit: { label: "Trend breaks", sentence: "Sells a stock when its own trend turns down." },
  run_end_pct: { label: "Run end", sentence: `If the pot falls this far below its peak, ${NAME} sells everything and ends the run.`,
    risk: "Without the run end, a 1987-style day could cost about a third of the pot, and nothing stops a slide." },
  level: { label: "How bold", sentence: "Sets in stocks overall, one stock, the daily loss cap and the run end, unless you set them by hand.", options: {
    conservative: { label: "Steady" }, balanced: { label: "Balanced" }, aggressive: { label: "Hunter" } } },
  max_exposure_pct: { label: "In stocks overall", sentence: "Up to this share of the pot is invested." },
  max_name_pct: { label: "One stock", sentence: "No stock above this share of the pot." },
  max_sector_pct: { label: "One sector", sentence: "No sector above this share of the pot." },
  min_cash_pct: { label: "Cash aside", sentence: "Always kept in cash, plus a 3% reserve for costs." },
  max_gap_loss_pct: { label: "Overnight gap test", sentence: "Skips a stock if a gap this size overnight would hurt the pot too much." },
  daily_loss_pct: { label: "Daily loss cap", sentence: `After a day this bad, ${NAME} stops buying until the next day. It does not sell.`,
    risk: `Without it, ${NAME} keeps buying on a very bad day; only the run end stops it.` },
  pass_cap: { label: "Orders per pass", sentence: "A backstop: at most 120 orders in one decision." },
  net_failsafe_stops: { label: "Emergency stops", sentence: "Only for rules tested with stop orders. Trend momentum and 12-1 momentum band were not: they sell by their list, so this net does nothing for them.",
    risk: `A rule with stop orders would have nothing under its stocks while ${NAME} is quiet.` },
  net_watchdog: { label: "Backup guard", sentence: `A separate process watches ${NAME} and acts if it goes quiet. Main run only.`,
    risk: `Without the backup guard, nobody acts if ${NAME} freezes during the day until the last-resort stop, 4 minutes before the close.` },
  net_deadman: { label: "Last-resort stop", sentence: `If ${NAME} has not checked in for 3 minutes, the database acts, even with the Mac off. Main run only.`,
    risk: "Without it, a Mac that sleeps through the close leaves the run unwatched overnight." },
  net_auto_halts: { label: "Automatic halts", sentence: `${NAME} stops buying when a check fails: bad data, a stock split, a broken limit.`,
    risk: `Without automatic halts, ${NAME} can buy on bad data, such as a price that missed a 10-for-1 split.` },
  test_on_past_prices: { label: "Test it on past prices", sentence: "Your Mac tries this setup once on past prices." },
  preopen_review: { label: "Show me first", sentence: "Before the open, you see the plan and can stop it." },
  ...BUILDER_WORDS,
};

export const label = (f: ProfileField) => WORDS[f.key]?.label ?? f.label;
export const sentence = (f: ProfileField) => WORDS[f.key]?.sentence ?? f.help;
export const risk = (f: ProfileField) => WORDS[f.key]?.risk ?? f.warning ?? "";
export const optionLabel = (f: ProfileField, o: string) => WORDS[f.key]?.options?.[o]?.label ?? o;

/** The exact words that unlock a save with a net off: "turn off", any case, trimmed (contract: kb_profile_save). */
export const CONFIRM_WORDS = "turn off";
export const isTurnOff = (typed: string) => typed.trim().toLowerCase() === CONFIRM_WORDS;

/** A field's type, compared through this so the event-type check of tests/test_kb_health_events_sql.py (which reads
 *  every `type === "..."` in apps/web/src as a health event) does not take setting types for events. */
export const is = (f: ProfileField, t: ProfileField["type"]) => f.type === t;
export const fieldMap = (caps: Capabilities) => new Map(caps.fields.map((f) => [f.key, f]));
/** The settings a Custom profile may change (the kind's `editable`, or every field that lists custom). */
export function customKeys(caps: Capabilities): Set<string> {
  const k = caps.kinds.find((x) => x.kind === "custom");
  return new Set(k ? k.editable : caps.fields.filter((f) => f.kinds.includes("custom")).map((f) => f.key));
}

export const levelOf = (s: Settings): Level => (s.level === "conservative" || s.level === "aggressive" ? s.level : "balanced");

/** Kaibo default's value of a setting at a level (by_level defaults are {conservative, balanced, aggressive}). */
export function defaultFor(f: ProfileField, level: Level): Json {
  if (f.by_level && f.default && typeof f.default === "object" && !Array.isArray(f.default)) return (f.default as Record<string, Json>)[level] ?? null;
  return f.default;
}

/** Every setting's value: the saved (sparse) one, else Kaibo default's for the profile's level. */
export function effective(caps: Capabilities, s: Settings): Settings {
  const lv = levelOf(s), out: Settings = {};
  for (const f of caps.fields) out[f.key] = Object.prototype.hasOwnProperty.call(s, f.key) ? s[f.key] : defaultFor(f, lv);
  return out;
}

export const same = (a: Json | undefined, b: Json | undefined) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** A setting that can be switched off and is off: a number at null, a bool at false. */
export function isOff(f: ProfileField, v: Json | undefined): boolean {
  if (!f.off_ok) return false;
  if (is(f, "bool")) return v === false;
  if (is(f, "number") || is(f, "int")) return v === null || v === undefined;
  return false;
}
/** A row with an on/off switch: off-able settings, and plain switches (Show me first). */
export const hasSwitch = (f: ProfileField) => f.off_ok || is(f, "bool");

/** The nets that are off while Kaibo default has them on (the server's `nets_off`, worked out on the device). */
export function netsOff(caps: Capabilities, eff: Settings): string[] {
  const lv = levelOf(eff);
  return caps.fields.filter((f) => f.is_net && isOff(f, eff[f.key]) && !isOff(f, defaultFor(f, lv))).map((f) => f.key);
}

/** What the save sends: only the settings that differ from Kaibo default at the chosen level (absent = default). */
export function payload(caps: Capabilities, draft: Settings, keys: Set<string> = customKeys(caps)): Settings {
  const eff = effective(caps, draft), lv = levelOf(eff), out: Settings = {};
  for (const f of caps.fields) {
    if (!keys.has(f.key)) continue;
    if (!same(eff[f.key], defaultFor(f, lv))) out[f.key] = eff[f.key];
  }
  return out;
}

/** The keys whose value differs between two effective settings (the "was X" markers and the change count). */
export function changed(caps: Capabilities, before: Settings, after: Settings): string[] {
  return caps.fields.filter((f) => !same(before[f.key], after[f.key])).map((f) => f.key);
}

/** The value a switched-on number starts at: Kaibo default's at the level, or the lowest it may be. */
export function onValue(f: ProfileField, level: Level): number {
  const d = defaultFor(f, level);
  if (typeof d === "number") return d;
  return STARTS[f.key] ?? f.min ?? 0;
}

const num = (n: number) => (Number.isInteger(n) ? String(n) : String(Number(n.toFixed(2))));
/** A value in words: "15%", "0.10%", "30", "off", "Trend momentum". */
export function show(f: ProfileField, v: Json | undefined): string {
  if (hasSwitch(f) && is(f, "bool")) return v === false ? "off" : "on";
  if (isOff(f, v) || (f.off_ok && v == null)) return "off";
  if (typeof v === "number") {
    if (f.unit === "%") return f.key === "atr_risk_pct" ? `${v.toFixed(2)}%` : `${num(v)}%`;
    const [a, b] = AFFIX[f.key] ?? ["", ""];
    return `${a}${num(v)}${b}`;
  }
  if (typeof v === "string") return is(f, "enum") ? optionLabel(f, v) : v;
  if (Array.isArray(v)) return `${v.length}`;
  return v == null ? "none" : String(v);
}

/** The range in words: "One stock: 1% to 100%". */
export function rangeWords(f: ProfileField): string {
  const u = f.unit === "%" ? "%" : "";
  return `${label(f)}: ${num(f.min ?? 0)}${u} to ${num(f.max ?? 0)}${u}`;
}

/** A typed number checked against the field's range; the server refuses (never clamps), so the field says why first. */
export function checkTyped(f: ProfileField, text: string): { value: number } | { error: string } {
  const t = text.trim().replace(/%$/, "").replace(",", ".");
  const n = t === "" ? NaN : Number(t);
  if (!Number.isFinite(n)) return { error: `Type a number. ${rangeWords(f)}` };
  if ((f.min != null && n < f.min) || (f.max != null && n > f.max)) return { error: rangeWords(f) };
  if (is(f, "int") && !Number.isInteger(n)) return { error: `${label(f)}: a whole number` };
  return { value: n };
}

/** Cross-field rules the server checks too (contract "Cross-field"): the field it names and why. */
export function crossErrors(eff: Settings): Record<string, string> {
  const out: Record<string, string> = {};
  const enter = eff.enter_top_pct, exit = eff.exit_top_pct;
  if (typeof enter === "number" && typeof exit === "number" && exit < enter)
    out.exit_top_pct = `Leaves the top must be at least Buy from the top (${num(enter)}%).`;
  return out;
}

/** The Which stocks row: "S&P 500", "S&P 500 minus 3", "2 sectors", "Your list", "12 picked stocks". */
export function universeWords(eff: Settings): string {
  const ex = Array.isArray(eff.universe_exclude) ? eff.universe_exclude.length : 0;
  const minus = ex ? ` minus ${ex}` : "";
  switch (eff.universe) {
    case "sectors": { const n = Array.isArray(eff.universe_sectors) ? eff.universe_sectors.length : 0; return `${n} sector${n === 1 ? "" : "s"}${minus}`; }
    case "list": return `Your list${minus}`;
    case "picked": { const n = Array.isArray(eff.universe_symbols) ? eff.universe_symbols.length : 0; return `${n} picked stock${n === 1 ? "" : "s"}${minus}`; }
    default: return `S&P 500${minus}`;
  }
}

/** One phrase of "What this run does": its words, its hue (a COLOURS.md tone or sector) and whether it says a net is off. */
export interface Phrase { t: string; hue?: string; bad?: boolean }

/** "What this run does" (profiles_v1.md 3.5 step 6, 3.6 summary card; INTERACTIONS.md Review) as coloured phrases. */
export function summaryParts(caps: Capabilities, eff: Settings): Phrase[] {
  const f = fieldMap(caps);
  const v = (k: string) => { const x = f.get(k); return x ? show(x, eff[k]) : ""; };
  const uni = universeWords(eff).replace(/^S&P 500/, "the S&P 500").replace(/^Your list/, "your list");
  const rule = f.get("rule") ? v("rule") : "Trend momentum";
  const w = (t: string): Phrase => ({ t }), p = (t: string, hue: string): Phrase => ({ t, hue }), bad = (t: string): Phrase => ({ t, bad: true });
  return [
    w("Buys up to "), p(`${v("max_names")} stocks`, "violet"), w(" of "), p(uni, "blue"), w(" by "), p(rule, "violet"), w(", "),
    p(eff.schedule === "monthly" ? "once a month" : "once a week", "gold"), w(", "),
    eff.market_filter === false ? bad("whatever the market does") : p("while SPY is above its 200-day average", "orange"),
    w("; sells a stock when it leaves "), p(`the top ${v("exit_top_pct")}`, "teal"), eff.trend_exit === false ? w("") : w(" or its trend breaks"), w("; "),
    eff.run_end_pct == null ? bad("never sells everything on a fall (run end off)") : p(`sells everything at ${v("run_end_pct")} below peak`, "pink"), w("; "),
    eff.max_name_pct == null ? bad("no limit on one stock") : p(`no stock above ${v("max_name_pct")}`, "blue"), w(", "),
    eff.max_sector_pct == null ? bad("no limit on one sector") : p(`no sector above ${v("max_sector_pct")}`, "cyan"), w("."),
  ].filter((x) => x.t);
}

/** The same sentence as plain words. */
export const summary = (caps: Capabilities, eff: Settings) => summaryParts(caps, eff).map((x) => x.t).join("");

/** Per group: "4 of 4 on" for groups with switches, and whether any of its nets is off (the count turns amber). */
export function groupCount(caps: Capabilities, g: Group, eff: Settings): { text: string; warn: boolean } {
  const f = fieldMap(caps), off = new Set(netsOff(caps, eff));
  const fields = g.keys.map((k) => f.get(k)).filter((x): x is ProfileField => !!x);
  const warn = fields.some((x) => off.has(x.key) || (x.key === "market_filter" && eff.market_filter === false));
  if (g.id === "stocks") return { text: universeWords(eff), warn };
  const sw = fields.filter((x) => x.off_ok && !rowOf(x.key)?.unused);
  if (g.id === "buys" || !sw.length) return { text: `${fields.length} settings`, warn };
  return { text: `${sw.filter((x) => !isOff(x, eff[x.key])).length} of ${sw.length} on`, warn };
}

/** A refusal in words (contract "Error codes"), and the setting it names when there is one. */
export function refusal(e: unknown, caps: Capabilities | null): { text: string; key: string | null } {
  const x = (e ?? {}) as { code?: string; message?: string; hint?: string };
  const f = caps && x.hint ? caps.fields.find((y) => y.key === x.hint) ?? null : null;
  switch (x.code) {
    case "22023": return { text: f ? `${label(f)}: ${x.message ?? "refused"}` : `Refused: ${x.message ?? "a setting is not allowed"}`, key: f?.key ?? (x.hint === "name" ? "name" : null) };
    case "KB428": return { text: "Saving with a safety net off needs the typed turn off.", key: null };
    case "KB409": return { text: `Someone saved version ${x.hint ?? "a newer version"} in between. Reload to see it; nothing was saved.`, key: null };
    case "23505": return { text: "Another profile already has this name.", key: "name" };
    case "54000": return { text: "You have 20 profiles, the most there can be. Delete one in Settings, under Runs and profiles, then save again.", key: null };
    case "42501": return { text: "Only the owner can save a profile.", key: null };
    case "P0002": return { text: "This profile no longer exists.", key: null };
    default: return { text: said(e, `The profile could not be saved: ${x.message ?? String(e)}`), key: null };
  }
}

/** The slider's step. A default that is not on the server's step (the daily loss cap at Steady, 0.75% on a 0.5 step)
 *  halves it, so the slider can stand on the value it starts at. */
export function stepOf(f: ProfileField): number {
  const st = f.step ?? 1, lo = f.min ?? 0;
  const values = f.by_level && f.default && typeof f.default === "object" && !Array.isArray(f.default) ? Object.values(f.default) : [f.default];
  const on = (n: number) => Math.abs((n - lo) / st - Math.round((n - lo) / st)) < 1e-6;
  return values.every((v) => typeof v !== "number" || on(v)) ? st : st / 2;
}

/** A database whose list still says the daily loss cap has no default (0103 before Product's correction of 22 Dec):
 *  the engine holds the level's own daily stop all the same, so the row shows that figure and stays closed until the
 *  server sends it, because "off" there would not switch it off. */
export function withDailyStop(caps: Capabilities): Capabilities {
  return { ...caps, fields: caps.fields.map((f) => (f.key === "daily_loss_pct" && f.default === null
    ? { ...f, by_level: true, live: false, default: { conservative: LEVELS.conservative.stop, balanced: LEVELS.balanced.stop, aggressive: LEVELS.aggressive.stop } }
    : f)) };
}
