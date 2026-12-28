// The Rules area's addresses (the web's own).
import { openPage } from "@/openPage";
import { router } from "expo-router";

export const RULES = "/rule/rules";
export const LISTS = "/rule/lists";
export const ruleHref = (id: string) => `${RULES}/${encodeURIComponent(id)}`;
export const listHref = (name?: string | null) => (name ? `${LISTS}?list=${encodeURIComponent(name)}` : LISTS);
export const go = (to: string) => { router.push(to as never); };
/** Back to the library, whatever was opened on the way (a rule opened on its own has no library behind it). */
export const toRules = () => { openPage(RULES as never); };
