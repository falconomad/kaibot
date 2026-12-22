// The Safety nets of a saved Custom profile as a short list (clean-up of 22 Dec 2026, cleanup.md 17): the order, the icon and
// the one line of each; the whole sentence and what switching it off risks are in its sheet. Pure: web and phones.
import { NAME } from "../../brand/brand";
import { VIEW_ICON } from "../../lib/rulesview";
import { rowOf } from "../../lib/safetynets";
import type { Capabilities, ProfileField, Settings } from "./contract";
import { fieldMap, isOff, risk } from "./model";

const DB = "M5 6.5 A7 3 0 1 0 19 6.5 A7 3 0 1 0 5 6.5 M5 6.5 V17.5 A7 3 0 0 0 19 17.5 V6.5 M5 12 A7 3 0 0 0 19 12";
const NETS: Record<string, { icon: string; short: string }> = {
  net_watchdog: { icon: VIEW_ICON.eye, short: `Acts if ${NAME} goes quiet. Main run only` },
  net_deadman: { icon: DB, short: "The same from the database, Mac off. Main run only" },
  net_auto_halts: { icon: VIEW_ICON.pause, short: "Stops buying on bad data, a split or a broken limit" },
  net_failsafe_stops: { icon: VIEW_ICON.sell, short: "Not in use: this rule sells by its list" },
  preopen_review: { icon: VIEW_ICON.eye, short: "See the plan before the open and stop it" },
};
export interface NetView { f: ProfileField; icon: string; short: string; tone: "green" | "amber" | "grey"; off: boolean; /** switched off, and it matters */ warn: boolean; live: boolean; unused: string | null }
/** The nets this server knows, in the drawing's order. On is green, off amber; what is not in use or not read yet is grey. */
export function netViews(caps: Capabilities, eff: Settings): NetView[] {
  const map = fieldMap(caps);
  return Object.entries(NETS).flatMap(([key, n]) => {
    const f = map.get(key);
    if (!f) return [];
    const unused = rowOf(key)?.unused ?? null, live = f.live && !unused, off = isOff(f, eff[key]), warn = off && f.is_net && !!risk(f);
    return [{ f, ...n, off, warn, live, unused, tone: !live || !f.is_net ? "grey" as const : off ? "amber" as const : "green" as const }];
  });
}
/** "No changes", "1 change", "3 changes"; and the nets under it. */
export const changesWord = (n: number) => (n === 0 ? "No changes" : `${n} change${n === 1 ? "" : "s"}`);
export const netsWord = (n: number) => `${n} net${n === 1 ? "" : "s"} off`;
