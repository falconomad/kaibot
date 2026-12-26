// R17-APP-2: a run whose every rule is retired buys nothing, and neither does the next one: only the line the engine names, in the Mac's
// `.env`, brings a retired rule back (decisions 15 and 17). What the pages say of it: Home and Safety (lib/statusrows.ts), the start sheet
// (profiles/startview.ts) and the Rule page. Pure.
import { NAME } from "../brand/brand";
import { type MultiDay, baseRule, multiDayFrom, noneActive, parseRetired, retiredText } from "./experiment";
import { ruleName } from "./explain";

export const NO_NEW_RUN = "A new run does not switch it back on.";
/** R18-APP-2: the last step where this run's own book reached its end line (`multi_day.book`: ended): the engine never opens it again, so with
 *  the rule switched back on it still buys nothing. */
export const THEN_NEW = "Then start a new paper run: this one buys nothing more.";
/** On the Rule page, in place of "Start a new paper run". */
export const RETIRED_RULE = `This rule is retired: it buys nothing, in this run or a new one, until you switch it back on at the Mac.`;
/** The engine's own line (engine/live_daily.py reenable_value), only when it has that shape: it is shown to be copied. */
const LINE = /^KAIBOT_REENABLE=[\w~]{1,80}:[\w.:-]{1,60}$/;

/** Null: a rule of the run still trades, or the check-in names none. */
export function retiredRun(md: MultiDay | null): { rule: string; why: string; lines: string[]; /** this run's book has ended */ over: boolean } | null {
  if (!noneActive(md)) return null;
  const raw = (md!.raw.rules ?? {}) as Record<string, { reenable?: unknown } | null>;
  return { over: md!.bookEnded, rule: md!.rules.map((r) => ruleName(r.rule)).join(" and "),
    why: md!.rules.map((r) => { const p = parseRetired(r.note ?? ""); return retiredText(ruleName(r.rule), p.fellPct, p.session); }).join(" "),
    lines: md!.rules.map((r) => raw[r.rule]?.reenable).filter((x): x is string => typeof x === "string" && LINE.test(x)) };
}
/** How it comes back, as paragraphs (a command in back quotes). */
export const backOn = (r: { lines: string[]; over: boolean }): string[] => [
  r.lines.length ? `${NO_NEW_RUN} Only you can, at the Mac: add this line to ${NAME}'s \`.env\` file and start ${NAME} again.` : `${NO_NEW_RUN} Only you can, at the Mac. The line it needs is not in the last check-in.`,
  ...r.lines.map((x) => `\`${x}\``), ...(r.over ? [THEN_NEW] : []), ...(r.lines.length ? [`Take the line out again afterwards. It counts once, for this retirement only.`] : [])];
/** Under the pot, before a main run starts: the rule it would use (`rule`; null: not known) is retired. `detail`: the engine's check-in. */
export function startsRetired(detail: unknown, rule: string | null): string | null {
  return rule && multiDayFrom(detail)?.rules.some((r) => baseRule(r.rule) === rule && r.retired)
    ? `${ruleName(rule)} is retired: this run will buy nothing until you switch it back on at the Mac. Safety has the line to add.` : null;
}
