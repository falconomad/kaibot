// The Rules area's addresses (the web's own) and what one screen hands to the next beside them. The web keeps these in the
// history's state; here they wait in memory and are taken once, by the screen that opens next.
import { router } from "expo-router";
import type { Draft } from "@kaibot/shared/ruleDraft";

export const RULES = "/rule/rules";
export const LISTS = "/rule/lists";
export const ruleHref = (id: string) => `${RULES}/${encodeURIComponent(id)}`;
export const listHref = (name?: string | null) => (name ? `${LISTS}?list=${encodeURIComponent(name)}` : LISTS);

export interface Handoff { /** a draft from "Describe an idea" */ draft?: Draft; /** an example's id */ template?: string; /** the lock's first answer was lost */ alreadyLocked?: boolean; /** the name of a draft just discarded */ discarded?: string }
let waiting: Handoff | null = null;
export const hand = (h: Handoff) => { waiting = h; };
export const take = (): Handoff | null => { const h = waiting; waiting = null; return h; };
export const go = (to: string, h?: Handoff) => { waiting = h ?? null; router.push(to as never); };
/** Back to the library, whatever was opened on the way (a rule opened on its own has no library behind it). */
export const toRules = (h?: Handoff) => { waiting = h ?? null; router.navigate(RULES as never); };
