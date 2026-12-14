// #1370: the word list applied to text written outside apps/web (see lib/words.ts for the list itself).
import { NAME } from "../brand/brand";

/** Text written outside apps/web and shown as it is (the engine's event names, generated from
 *  src/kaibot/engine/event_names.py, and its reasons) still uses the project's words. On its way to the screen it
 *  passes through here, like brandText for the name; the source keeps its wording (a Backend hand-off, #1370). */
const PLAIN: [RegExp, string][] = [
  [/\bWatchdog flattened\b/g, "Backup guard sold everything"],
  [/\bFlatten and stop\b/g, "Sell everything and end the run"],
  [/\bflatten and stop\b/g, "sell everything and end the run"],
  [/\bWatchdog\b/g, "Backup guard"], [/\bwatchdog\b/g, "backup guard"],
  [/\bSafety net\b/g, "Last-resort stop"], [/\bsafety net\b/g, "last-resort stop"],
  [/\bDead-man check\b/gi, "Last-resort check"],
  [/\bPre-open reviewer\b/g, "News check"], [/\bpre-open reviewer\b/g, "news check"],
  [/\bShadow strateg(?:y|ies) scored\b/g, "Rules watched, not traded, scored"],
  [/\bShadow strategy error\b/g, "Error in a rule watched, not traded"],
  [/\bthe multi-day book\b/g, "the pot"], [/\bThe multi-day book\b/g, "The pot"], [/\bMulti-day book\b/g, "Pot"],
  [/\bPause entries\b/g, "Pause buying"], [/\bResume entries\b/g, "Resume buying"],
  [/\bThe engine\b/g, NAME], [/\bthe engine\b/g, NAME], [/\bEngine (?=started|stopped|error|heartbeat|took)/g, `${NAME} `],
  [/\breconcil(?:e|ed|iation)\b/gi, "check against the broker"],
];
export function plainWords<T extends string | null | undefined>(s: T): T {
  if (typeof s !== "string") return s;
  let t: string = s;
  for (const [re, to] of PLAIN) t = t.replace(re, to);
  return t as T;
}
