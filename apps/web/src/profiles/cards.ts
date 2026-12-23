// The four profile cards' words and order (profiles_v1.md section 1), shared by the web's picker and the phone app's.
import { NAME } from "../brand/brand";
import { SHIELDS } from "../lib/safetynets";
import { KINDS, type ProfileKind } from "./types";

export interface CardWords { title: string; promise: string; choose: string; chooseLong: string; shields: string }

/** The approved words of each card (profiles_v1.md section 1, prototype Picker). */
export const CARD: Record<ProfileKind, CardWords> = {
  default: { title: `${NAME} default`, promise: `${NAME} does it all. Every safety net on.`, choose: "nothing", chooseLong: "",
    shields: `All ${SHIELDS.length} safety nets on and locked.` },
  guided: { title: "Guided", promise: `Pick how bold. ${NAME} does the rest.`, choose: "1 thing:", chooseLong: "the level",
    shields: `All ${SHIELDS.length} safety nets on and locked.` },
  flexible: { title: "Flexible", promise: "Pick how bold, and call the market yourself.", choose: "2 things:", chooseLong: "the level and the market filter",
    shields: `${SHIELDS.length - 1} locked on · market filter: yours.` },
  custom: { title: "Custom", promise: "Every dial is yours. Paper only.", choose: "everything", chooseLong: "",
    shields: "All start on. Each is yours to switch." },
};

/** How much the owner chooses, 1 to 4: the card's meter. */
export const meterOf = (k: ProfileKind) => KINDS.indexOf(k) + 1;

/** The card's shields: filled (on and locked), or an outline with a dot (the owner's to switch). Flexible: the market
 *  filter is the one outlined shield, drawn last (prototype). */
export function shieldsOf(kind: ProfileKind): { key: string; filled: boolean }[] {
  const order = kind === "flexible" ? [...SHIELDS.filter((s) => s.key !== "market_filter"), ...SHIELDS.filter((s) => s.key === "market_filter")] : SHIELDS;
  return order.map((s) => ({ key: s.key, filled: kind !== "custom" && !(kind === "flexible" && s.key === "market_filter") }));
}

/** "Guided. Pick how bold. You choose 1 thing: the level. All 12 safety nets on and locked." */
export const cardName = (k: ProfileKind) => {
  const c = CARD[k];
  return `${c.title}. ${c.promise} You choose ${c.choose}${c.chooseLong ? ` ${c.chooseLong}` : ""}. ${c.shields}`;
};

export const CUSTOM_NOTE = "Results are labelled Custom paper run: not tested.";

/** The picker's own words (pages/Onboarding.tsx). */
export const PICKER_WORDS = {
  first: "Start your first paper run", more: "How much do you want to choose?",
  lead: "All four trade paper money only. You can add another profile later and run it side by side.",
  notLive: `Guided, Flexible and Custom arrive with the next ${NAME} release. ${NAME} default can start now.`,
  soon: `Arrives with the next ${NAME} release.`,
} as const;
