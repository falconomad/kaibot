// The builder's own sentences, for both apps.
import { NAME } from "../../brand/brand";
import type { Capabilities, ProfileDetail } from "../custom/contract";
import { changed, effective, fieldMap, label, same, show } from "../custom/model";
import { LIST_WORD, STEPS, dropped } from "./model";

export const DAILY = "Checked every trading day on the closing price, sold near the next close. After a sudden drop the loss can be bigger than the number you set.";
export const SWINGS = { on: "In normal days' moves of that stock: a jumpy one gets more room, a calm one less.", off: "“By its own swings” gives a jumpy stock more room and a calm one less." } as const;
export const ALWAYS = ["Paper money only", `One ${NAME} at a time`, "No AI sets a price, a size, a stop or an exit", "No borrowing, no betting on falls", "Your Stop and sell button"];
export const NEW_RUN = "A run that holds stocks keeps the signals that bought them. After a change here it buys nothing more: start a new run to use the new ones.";
export const netWord = (off: number) => (off ? `${off} safety net${off === 1 ? "" : "s"} off` : "All safety nets on");
/** The Rules page's line under an unfinished rule. */
export const notFinished = (seen: number) => `Not finished: ${Math.min(seen, STEPS.length)} of ${STEPS.length} steps`;

/** "Stop loss 10% to 8%, Take profit off to 25%": what one version changed of the one before it. */
export function versionWords(caps: Capabilities, now: ProfileDetail["settings"], before: ProfileDetail["settings"] | null): string {
  if (!before) return "first save";
  const a = effective(caps, before), b = effective(caps, now), m = fieldMap(caps), keys = changed(caps, a, b);
  const say = keys.slice(0, 2).map((k) => { const f = m.get(k)!; return `${label(f)} ${show(f, a[k])} to ${show(f, b[k])}`; });
  return keys.length ? `${say.join(", ")}${keys.length > 2 ? ` and ${keys.length - 2} more` : ""}` : same(before, now) ? "the same settings" : `no setting ${NAME} uses`;
}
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
