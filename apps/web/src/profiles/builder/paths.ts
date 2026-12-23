// The builder's addresses, for both apps (the phone app has the same ones).
import type { Draft } from "./drafts";

export const RULES_HOME = "/rule/rules", NEW_RULE = `${RULES_HOME}/new`;
export const savedPath = (id: number) => `/profiles/custom/${id}`;
export const editPath = (id: number, s?: string) => `${savedPath(id)}/edit${s ? `?s=${s}` : ""}`;
export const draftPath = (key: string, s?: string) => `/profiles/custom?d=${encodeURIComponent(key)}${s ? `&s=${s}` : ""}`;
/** An unfinished rule, at the step it was left at. */
export const goOn = (d: Draft) => (d.id !== null ? editPath(d.id, d.step) : draftPath(d.key, d.step));
/** An old rule card, or one of the owner's lists, as the start of a new rule. */
export const asNewRule = (id: string) => `${NEW_RULE}?card=${encodeURIComponent(id)}`;
export const listAsNewRule = (name: string) => `${NEW_RULE}?list=${encodeURIComponent(name)}`;
