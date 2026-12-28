// R9 "Describe an idea" (decision 25 section 2 point 7; #1457; audit5 6.7): the rule drafter's answer, read and checked
// on this side too. Pure, no React, no network; unit-tested in ruleDraft.test.ts.
//
// What the drafter may do: turn the owner's sentence into a DRAFT of the rule card's fields (kb_rule_save's p_rule keys:
// name, universe, signals, holds, cadence, filter, why), each filled field marked "suggested", or answer one sentence
// ("That needs something kaibo does not have: ..."). The owner edits and saves; freezing and the month's three tests
// then work as for any rule. The card has no field for price, size, stop or exit, so an answer that carries any key the
// card does not have, or a value outside the grammar, is not used at all: nothing is filled ("not a rule card").
// The server checks the same against migration 0073's rules; this check is the second key, not the first.
import { ENTER_MAX, ENTER_MIN, NAME_MAX, SIGNALS, STAY_MAX, WHY_MAX, currentMenu, type RuleFields, type Weekday } from "./rules";
import { NAME } from "../brand/brand";
import { why } from "./errorwords";

/** The longest description the box takes (the server takes the same). */
export const IDEA_MAX = 500;

export type DraftKey = "name" | "universe" | "signals" | "holds" | "cadence" | "filter" | "why";
export const DRAFT_KEYS: DraftKey[] = ["name", "universe", "signals", "holds", "cadence", "filter", "why"];

/** A usable draft: the fields it fills (only those), the keys marked suggested, and the drafter's log row. */
export interface Draft {
  /** the fields the drafter filled, on top of what the builder already has */
  fields: Partial<RuleFields>;
  name: string | null;
  why: string | null;
  /** the keys it filled; each is tagged "suggested" until the owner changes it */
  suggested: DraftKey[];
  /** the drafter's log row (kb_rule_draft's logged_id), linked to the saved rule so its test plan says a drafter was used */
  loggedId: string | null;
  /** the owner's own words, shown above the draft */
  text: string;
}
export type DraftAnswer =
  | { kind: "draft"; draft: Draft }
  | { kind: "refused"; text: string }
  | { kind: "invalid" };
export const NEEDS_PREFIX = `That needs something ${NAME} does not have`;
export const DRAFTER_OFF = "The drafter is not switched on yet. You can fill in the steps yourself.";

const obj = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const only = (o: Record<string, unknown>, keys: string[]) => Object.keys(o).every((k) => keys.includes(k));
const int = (v: unknown) => (typeof v === "number" && Number.isInteger(v) ? v : null);
const DAYS = ["mon", "tue", "wed", "thu", "fri"];

class NotACard extends Error {}
const fail = (): never => { throw new NotACard(); };

/** One field of the draft, read strictly (0073's shapes); throws NotACard on anything outside the grammar. */
function readKey(k: DraftKey, v: unknown, lists: { id: number; name: string }[]): Partial<RuleFields> & { name?: string; why?: string } {
  switch (k) {
    case "name": {
      if (typeof v !== "string") return fail();
      const n = v.trim();
      return n.length >= 1 && n.length <= NAME_MAX ? { name: n } : fail();
    }
    case "why": {
      if (typeof v !== "string") return fail();
      const w = v.trim();
      return w.length >= 1 && w.length <= WHY_MAX ? { why: w } : fail();
    }
    case "universe": {
      const u = obj(v) ?? fail();
      if (!only(u, ["kind", "list_id"])) fail();
      if (u.kind === "sp500") return u.list_id === undefined || u.list_id === null ? { universe: "sp500", list: null, listId: null } : fail();
      if (u.kind !== "list") fail();
      const id = int(u.list_id) ?? fail();
      const l = lists.find((x) => x.id === id) ?? fail();
      return { universe: "list", list: l.name, listId: l.id };
    }
    case "signals": {
      if (!Array.isArray(v) || v.length < 1 || v.length > 2) fail();
      const known = new Set([...currentMenu(), ...SIGNALS].map((s) => s.id));
      const sigs = (v as unknown[]).map((s) => (typeof s === "string" && known.has(s) ? s : fail()));
      return new Set(sigs).size === sigs.length ? { signals: sigs } : fail();
    }
    case "holds": {
      const h = obj(v) ?? fail();
      if (!only(h, ["top", "keep_until_rank"])) fail();
      const top = int(h.top) ?? fail(), keep = int(h.keep_until_rank) ?? fail();
      return top >= ENTER_MIN && top <= ENTER_MAX && keep >= top && keep <= STAY_MAX ? { enterN: top, stayM: keep } : fail();
    }
    case "cadence": {
      const c = obj(v) ?? fail();
      if (!only(c, ["every", "day"])) fail();
      if (c.every === "month") return c.day === undefined || c.day === null ? { cadence: "monthly" } : fail();
      if (c.every !== "week") fail();
      const i = typeof c.day === "string" ? DAYS.indexOf(c.day) : -1, d = i || 5; // the card names the day the orders go out, `weekday` the close before it
      return i >= 0 ? { cadence: "weekly", weekday: d as Weekday } : fail();
    }
    case "filter":
      return v === "none" || v === "index_trend" ? { filter: v } : fail();
  }
}

/** kb_rule_draft's answer ({draft, suggested, refused, logged_id}) as one of: a usable draft, the drafter's one-sentence
 *  refusal, or "not a rule card" (nothing filled). A draft with no field at all is not a draft either. */
export function draftFrom(raw: unknown, text: string, lists: { id: number; name: string }[] = []): DraftAnswer {
  const o = obj(raw);
  if (!o) return { kind: "invalid" };
  const refused = typeof o.refused === "string" ? o.refused.trim() : "";
  if (refused) return { kind: "refused", text: refused };
  const d = obj(o.draft);
  if (!d || !only(d, DRAFT_KEYS)) return { kind: "invalid" };
  const filled = DRAFT_KEYS.filter((k) => d[k] !== undefined && d[k] !== null);
  if (!filled.length) return { kind: "invalid" };
  let acc: Partial<RuleFields> & { name?: string; why?: string } = {};
  try {
    for (const k of filled) acc = { ...acc, ...readKey(k, d[k], lists) };
  } catch (e) {
    if (e instanceof NotACard) return { kind: "invalid" };
    throw e;
  }
  const { name = null, why = null, ...fields } = acc;
  // "suggested" marks the fields the drafter filled; a key it lists but did not fill is not marked
  const said = Array.isArray(o.suggested) ? o.suggested.filter((k): k is DraftKey => DRAFT_KEYS.includes(k as DraftKey)) : filled;
  const suggested = filled.filter((k) => said.includes(k));
  const logged = o.logged_id === null || o.logged_id === undefined ? null : String(o.logged_id);
  return { kind: "draft", draft: { fields, name, why, suggested: suggested.length ? suggested : filled, loggedId: logged, text: text.trim() } };
}

/** The drafter's errors in words (the server's codes; anything else: its message). Nothing is ever saved by a failure. */
export function draftError(e: unknown): string {
  const x = e as { code?: string; message?: string; hint?: string };
  if (x?.code === "KB429") {
    // the server's message names the cap and its hint when it frees up ("again tomorrow (New York time)")
    const what = x.message ? `${x.message.charAt(0).toUpperCase()}${x.message.slice(1).replace(/[.\s]+$/, "")}. ` : "The drafter has used its allowance for now. ";
    const h = (x.hint ?? "").trim().replace(/[.\s]+$/, "");
    const when = !h ? "Try again later" : /^again\b/i.test(h) ? `Try ${h}` : `${h.charAt(0).toUpperCase()}${h.slice(1)}`;
    return `${what}${when}, or fill in the steps yourself`;
  }
  if (x?.code === "KB503") return "the drafter could not answer just now";
  if (x?.code === "42501") return "Only the owner can use the drafter";
  if (x?.code === "22023") return x.message ? `The description was not taken: ${x.message}` : "The description was not taken";
  return why(e);
}

/** The refusal: what the sentence filler cannot set. The twelve steps have more signals and settings than it knows (R40-WEB-1). */
export function refusalWords(text: string): string {
  const t = text.trim().replace(/\s+/g, " ").replace(/[.!?]+$/, ""), what = t.toLowerCase().startsWith(NEEDS_PREFIX.toLowerCase()) ? t.slice(NEEDS_PREFIX.length).replace(/^\s*:\s*/, "") : t;
  return `This cannot be filled in from a sentence: ${/^[A-Z][a-z]/.test(what) ? what.charAt(0).toLowerCase() + what.slice(1) : what}. If the 12 steps have it, set it there: start from an empty rule. Or leave it out of the sentence.`;
}
