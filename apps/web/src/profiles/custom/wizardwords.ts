// The Custom wizard's and dashboard's own sentences, for both apps.
import { NAME } from "../../brand/brand";
import { SOON } from "./rowstate";
import type { Universe } from "./universe";
import { universeSay } from "./universe";

/** Each step's heading (model.STEPS are the path's short names). */
export const STEP_TITLE = ["Which stocks?", "The rule", "When to sell", "Limits", "Safety nets", "Review"];
/** Step 1's sentence: what is picked (bold), and how to change it. */
export function stocksLine(u: Universe, live: boolean): [string, string] {
  const say = universeSay(u);
  return [`${say.charAt(0).toUpperCase() + say.slice(1)}.`, !live ? `Which stocks ${SOON}: the run trades the S&P 500.` : u.mode === "sp500" ? "Tap a sector to take it out." : "Tap a sector to add it or take it out."];
}
export const leftOut = (u: Universe) => (u.exclude.length ? `Leaves out ${u.exclude.join(", ")}` : "Nothing left out");
export const WIZ = {
  tag: "Custom · paper only", skip: "Skip to review", none: ["0 stocks:", " pick at least one."],
  list: "Use a list, or pick one by one", out: "Leave stocks out",
  filters: "Safety filters stay on: tradable, enough volume, $5 or more, enough history. Sector counts are from 16 Dec 2026.",
  nets: "All start on. Each one is yours to switch off, on paper only. Switch one to see what it protects against.",
  always: "Always on", alwaysText: `These keep ${NAME} honest. No profile can switch them off, Custom included.`,
  allOn: "Every safety net is on.", look: "Look at the nets again", next: "You pick the pot and start it on the next page.",
  does: "What this run does", review: "Review and save", fix: "Fix the values marked in red first",
} as const;
/** The dashboard's count: "2 changes · 1 net off". */
export const tally = (changes: number, off: number) => `${changes} change${changes === 1 ? "" : "s"} · ${off} net${off === 1 ? "" : "s"} off`;
export const saveLabel = (next: number, tests: boolean, busy: boolean) => (busy ? "Saving…" : `Save as version ${next}${tests ? " and test" : ""}`);
export const startNote = (version: number, dirty: boolean) => (dirty ? `This starts version ${version} as it was saved. Your changes are not saved yet.` : null);
