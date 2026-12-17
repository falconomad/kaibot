// R9 "Describe an idea" (decision 25 section 2 point 7; #1457; audit5 6.7): the rule drafter's answer, read and checked
// on this side too. Pure, no React, no network; unit-tested in ruleDraft.test.ts.
//
// What the drafter may do: turn the owner's sentence into a DRAFT of the rule card's fields (kb_rule_save's p_rule keys:
// name, universe, signals, holds, cadence, filter, why), each filled field marked "suggested", or answer one sentence
// ("That needs something kaibo does not have: ..."). The owner edits and saves; freezing and the month's three tests
// then work as for any rule. The card has no field for price, size, stop or exit, so an answer that carries any key the
// card does not have, or a value outside the grammar, is not used at all: nothing is filled ("not a rule card").
// The server checks the same against migration 0073's rules; this check is the second key, not the first.
import { ENTER_MAX, ENTER_MIN, NAME_MAX, SIGNALS, STAY_MAX, WHY_MAX, currentMenu, normalise, sentence, type RuleFields, type Weekday } from "./rules";
import { NAME } from "../brand/brand";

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

export const NOT_A_CARD = `The drafter's answer did not fit the rule card, so nothing was filled. You can fill in the five fields yourself.`;
export const NEEDS_PREFIX = `That needs something ${NAME} does not have`;
export const DRAFTER_OFF = "The drafter is not switched on yet. You can fill in the five fields yourself.";
export const DRAFT_COSTS = `A draft costs nothing. Testing it uses one of your 3 tests this month, like any rule; nothing is tested until you freeze it.`;
export const CANNOT_SET = `It cannot set prices, sizes, stops or exits: the rule card has no field for them. ${NAME} sets those from your level.`;

/** C7-9 (#1617): ideas to tap, each built only from the six signals of the menu, the two cadences and the one market
 *  filter (nothing the card cannot hold: no price, size, stop or exit, no figure about the future). */
export const IDEA_EXAMPLES = [
  "Steady risers, monthly, stay out in weak markets",
  "The 20 stocks with the strongest 12-month trend, every Friday",
  "Calm stocks that are near their 52-week high",
  "Strongest 6-month trend among the calmest stocks, weekly",
  "Stocks furthest above their 100-day average, once a month",
];

/** C7-9: the text a follow-up sends to the same drafter: the card as it is now, in words, then the owner's change.
 *  Cut to IDEA_MAX by shortening the card's words, never the change. */
export function changeText(f: RuleFields, change: string): string {
  const ask = ` Change: ${change.trim().replace(/\s+/g, " ")}`;
  const now = `The rule now: ${sentence(f)}`;
  const room = Math.max(0, IDEA_MAX - ask.length);
  return (now.length <= room ? now : `${now.slice(0, Math.max(0, room - 1)).trimEnd()}…`) + ask;
}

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
      const d = typeof c.day === "string" ? DAYS.indexOf(c.day) + 1 : 0;
      return d > 0 ? { cadence: "weekly", weekday: d as Weekday } : fail();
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

/** The builder's fields with a draft on top: only the keys the drafter filled change; the result stays in the grammar. */
export function applyDraft(base: RuleFields, d: Draft): RuleFields {
  return normalise({ ...base, ...d.fields });
}

/** Which draft key an edit of the builder touched, so that key loses its "suggested" tag. */
export function keyOfEdit(before: RuleFields, after: RuleFields): DraftKey[] {
  const out: DraftKey[] = [];
  if (before.universe !== after.universe || before.list !== after.list) out.push("universe");
  if (before.signals.join() !== after.signals.join()) out.push("signals");
  if (before.enterN !== after.enterN || before.stayM !== after.stayM) out.push("holds");
  if (before.cadence !== after.cadence || before.weekday !== after.weekday) out.push("cadence");
  if (before.filter !== after.filter) out.push("filter");
  return out;
}

/** The drafter's errors in words (the server's codes; anything else: its message). Nothing is ever saved by a failure. */
export function draftError(e: unknown): string {
  const x = e as { code?: string; message?: string; hint?: string };
  if (x?.code === "KB429") {
    // the server's message names the cap and its hint when it frees up ("again tomorrow (New York time)")
    const what = x.message ? `${x.message.charAt(0).toUpperCase()}${x.message.slice(1).replace(/[.\s]+$/, "")}. ` : "The drafter has used its allowance for now. ";
    const h = (x.hint ?? "").trim().replace(/[.\s]+$/, "");
    const when = !h ? "Try again later" : /^again\b/i.test(h) ? `Try ${h}` : `${h.charAt(0).toUpperCase()}${h.slice(1)}`;
    return `${what}${when}, or fill in the five fields yourself`;
  }
  if (x?.code === "KB503") return "the drafter could not answer just now";
  if (x?.code === "42501") return "Only the owner can use the drafter";
  if (x?.code === "22023") return x.message ? `The description was not taken: ${x.message}` : "The description was not taken";
  return x?.message ?? String(e);
}

/** The refusal as one sentence that always names what is missing as "something kaibo does not have". */
export function refusalWords(text: string): string {
  const t = text.trim().replace(/\s+/g, " ");
  const s = /[.!?]$/.test(t) ? t : `${t}.`;
  return s.toLowerCase().startsWith(NEEDS_PREFIX.toLowerCase()) ? s : `${NEEDS_PREFIX}: ${s.charAt(0).toLowerCase()}${s.slice(1)}`;
}

/** A draft handed over in the address's state (R3 to R4): only the shape draftFrom makes, read back through the grammar. */
export function isDraft(v: unknown): v is Draft {
  const o = obj(v);
  return !!o && obj(o.fields) !== null && Array.isArray(o.suggested) && o.suggested.every((k) => DRAFT_KEYS.includes(k as DraftKey))
    && typeof o.text === "string" && (o.name === null || typeof o.name === "string") && (o.why === null || typeof o.why === "string")
    && (o.loggedId === null || typeof o.loggedId === "string");
}
