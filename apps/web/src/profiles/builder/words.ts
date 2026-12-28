// The builder's own sentences, for both apps.
import { NAME } from "../../brand/brand";
import { pct1 } from "../../lib/rule";
import type { Capabilities, ProfileDetail, Settings } from "../custom/contract";
import { changed, effective, fieldMap, label, same, show } from "../custom/model";
import { fromSettings, sectorName, stocksWord, type ListRef } from "../custom/universe";
import { LIST_WORD, STEPS, TREND_JUMP, checkOn, dropped, isBand, lines } from "./model";

export const DAILY = "Checked every trading day on the closing price, sold near the next close. After a sudden drop the loss can be bigger than the number you set.";
export const SWINGS = { on: "In normal days' moves of that stock: a jumpy one gets more room, a calm one less.", off: "“By its own swings” gives a jumpy stock more room and a calm one less." } as const;
export const ALWAYS = ["Paper money only", `One ${NAME} at a time`, "No AI sets a price, a size, a stop or an exit", "No borrowing, no betting on falls", "Your Stop and sell button"];
export const NEW_RUN = "If you change the signals or the checks, a run that owns stocks still sells by the rule it has, stop loss included, but buys nothing more. Start a new run to use the change.";
/** The settings a run plays: of the newest version with the rule the engine runs (`now`), else of the version it began with (`began`). A version with another rule is
 *  refused while the run owns stocks (engine/core.py _judge_profile), so the one saved last may not be in force. */
export function inForce(caps: Capabilities, saved: ProfileDetail, began: number | null, /** the rule the engine says it runs now: changed while the run owned nothing, it is a newer one */ now: string | null): Settings {
  const ruleOf = (s: Settings) => effective(caps, s).rule, first = saved.versions.find((v) => v.version === began);
  const newest = (rule: unknown) => saved.versions.filter((v) => v.version >= (began ?? 0) && ruleOf(v.settings) === rule).sort((a, b) => b.version - a.version)[0]?.settings;
  return (now ? newest(now) : undefined) ?? (first && newest(ruleOf(first.settings))) ?? saved.settings;
}
/** What stands under the review's list: what comes after Save. */
export type Running = "none" | "takes" | /** another rule: NEW_RUN says it */ "other" | /** its run end was reached */ "over";
export const afterSave = (run: Running) => ({ none: "You pick the pot and start it on the next page.", takes: "Its paper run takes the change from the next session.", other: "", over: "Its paper run has ended: start a new run to use the change." })[run];
/** The pot has already fallen past this run end: the engine ends the run in the next session and sells every stock. Else null. */
export const endsRun = (fallPct: number, end: unknown): string | null => (typeof end === "number" && fallPct > 0 && fallPct >= end
  ? `The pot is ${pct1(fallPct)} below its peak: with a run end of ${end}% ${NAME} ends the paper run in the next session and sells every stock.` : null);
export const SAVE_ENDS = "Save and end the run";
/** The checks step while the 12-month band is chosen: the engine has no checks for it. */
export const BAND_CHECKS = "Checks do not work with this ranking. It uses three trends at once. Choose another signal on the step Signals, then set your checks here.";
export const netWord = (off: number) => (off ? `${off} safety net${off === 1 ? "" : "s"} off` : "All safety nets on");
/** The Rules page's line under an unfinished rule. */
export const notFinished = (seen: number) => `Not finished: ${Math.min(seen, STEPS.length)} of ${STEPS.length} steps`;

const some = (xs: string[]) => `${xs.slice(0, 3).join(", ")}${xs.length > 3 ? ` and ${xs.length - 3} more` : ""}`;
/** "added CVX, took out XOM". */
const swapped = (was: string[], is: string[]) => [["added", is.filter((x) => !was.includes(x))], ["took out", was.filter((x) => !is.includes(x))]].flatMap(([w, xs]) => (xs.length ? [`${w as string} ${some(xs as string[])}`] : [])).join(", ");
/** What one version did to the stocks: the names, never how many there were before and after. */
function stocksChanged(a: Settings, b: Settings, lists: ListRef[]): string[] {
  const x = fromSettings(a), y = fromSettings(b), names = (u: typeof x) => u.sectors.map(sectorName);
  const which = (u: typeof x) => (u.mode === "sp500" ? "the S&P 500" : u.mode === "sectors" ? some(names(u)) : u.mode === "picked" ? stocksWord(u.picked.length).replace(" ", " picked ") : lists.find((l) => l.id === u.listId)?.name ?? (u.picked.length ? `a list of ${stocksWord(u.picked.length)}` : "a list"));
  const other = x.mode !== y.mode || (x.mode === "list" && x.listId !== y.listId), to = which(x) === which(y) ? "another list" : `${which(x)} to ${which(y)}`;
  const diff = y.mode === "sectors" ? swapped(names(x), names(y)) : swapped(x.picked, y.picked), never = swapped(x.exclude, y.exclude);
  return [...(other ? [`Stocks: ${to}`] : diff ? [`${y.mode === "sectors" ? "Sectors" : "Stocks"}: ${diff}`] : []), ...(never ? [`Never buy: ${never}`] : [])];
}
/** "Stop loss 10% to 8%, Take profit off to 25%": what one version changed of the one before it. */
export function versionWords(caps: Capabilities, now: ProfileDetail["settings"], before: ProfileDetail["settings"] | null, lists: ListRef[] = []): string {
  if (!before) return "first save";
  const a = effective(caps, before), b = effective(caps, now), m = fieldMap(caps), rank = (e: Settings) => lines(caps, e).signals.long, ranks = rank(a) !== rank(b), own = /^own_(signal|weight)/;
  const keys = changed(caps, a, b), rest = keys.filter((k) => !k.startsWith("universe") && !own.test(k) && !(k === "rule" && ranks && !isBand(a) && !isBand(b)));
  const say = [...stocksChanged(a, b, lists), ...(ranks ? [`Ranks by: ${rank(a)} to ${rank(b)}`] : []), ...rest.map((k) => { const f = m.get(k)!; return `${label(f)} ${show(f, a[k])} to ${show(f, b[k])}`; })];
  return say.length ? `${say.slice(0, 2).join(", ")}${say.length > 2 ? ` and ${say.length - 2} more` : ""}` : same(before, now) || keys.length ? "the same settings" : `no setting ${NAME} uses`;
}
/** "Trend breaks", as the rule that is chosen does it: it sells, and it buys no such stock either. */
export const trendExitWords = (eff: Settings): string => (isBand(eff) ? "Does nothing with this ranking: it sells by place only."
  : `Sells a stock that falls below its average price or moves more than ${TREND_JUMP}% in one day. It also buys no stock that is below that average or made such a move in the last 90 trading days.`);
/** Under "No big jumps": the trend exit is the stricter one while it is on. */
export const jumpNote = (eff: Settings): string | null => (checkOn(eff, "check_jump_max") && Number(eff.check_jump_max) > TREND_JUMP && eff.trend_exit !== false && !isBand(eff)
  ? `Trend breaks is on, on the step Take profit: with it, ${TREND_JUMP}% is the limit.` : null);
/** What happens to sizes while "Bring sizes back in line" is off: the rule's own habit, not nothing. */
export const resizeNote = (eff: Settings): string | null => (eff.resize_off_pct != null ? null : eff.market_action === "hold_half" ? `Off: with “Hold half”, ${NAME} still does this at every decision, for a stock that is 10% off its size.` : isBand(eff) ? "Off: this ranking sets a stock's size once, when it buys."
  : `Off: ${NAME} still does this ${eff.schedule === "monthly" || eff.schedule === "quarterly" ? "at about every second decision" : "every second week"}, for a stock that is 10% off its size.`);

/** A rule that loses its picked list does not stand still: it buys from the default stocks. */
export const wholeIndex = (out: string[]) => (out.includes(LIST_WORD) ? " Until then this rule picks from the whole S&P 500." : "");
/** Stored settings the engine does not use yet, named: on the rule's page, and in the builder, where a save leaves them out. */
export function notUsed(caps: Capabilities, s: ProfileDetail["settings"], saving = false): string | null {
  const x = dropped(caps, s), it = x.length > 1 ? "them" : "it";
  return !x.length ? null : saving ? `Saving leaves out ${x.join(", ")}: ${NAME} does not use ${it} yet. Set ${it} again once ${NAME} does.${wholeIndex(x)}` : `Stored with this rule, but ${NAME} does not use ${it} yet: ${x.join(", ")}.`;
}
/** "Go back" to an earlier version while a change to the rule is unfinished: asked first, it would be replaced. */
export const GO_BACK = { title: (v: number) => `Go back to version ${v}?`, text: "You have changes to this rule that are not saved yet. Going back drops them.", go: "Drop them and go back", keep: "Keep my changes" } as const;
/** The rule of the main run while the list of rules is not read yet, or could not be. */
export const MAIN_RUN = "Your main run";
