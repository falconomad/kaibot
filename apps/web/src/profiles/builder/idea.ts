// New rule, without the DOM: a start made a draft, and an idea in a sentence made settings, for both apps.
// The drafter (a language model) may name signals, stocks, the day and the market filter, never a number: how many stocks, a
// size, a stop or an exit come from the safe defaults or from the owner's own typed figures (model.ts exitsFromWords).
import { NAME } from "../../brand/brand";
import { newKey } from "../../lib/intentkey";
import { DRAFTER_OFF, draftError, draftFrom, refusalWords } from "../../lib/ruleDraft";
import { DEFAULT_FIELDS, normalise, type RuleFields } from "../../lib/rules";
import { rulesRpc } from "../../lib/rulesRpc";
import { said } from "../../lib/writes";
import type { Capabilities, ProfileDetail, Settings } from "../custom/contract";
import { changed, effective } from "../custom/model";
import { waysOpen } from "../custom/universe";
import { draftOf, editKey, keepDraft, type Draft } from "./drafts";
import { LIST_WORD, STEPS, dropped, exitsFromWords, figuresLeft, fromCard, readable, withoutExits, type StepId } from "./model";
import { draftPath, editPath } from "./paths";

/** What an idea in words may set: never a count, a size, a stop or an exit from the drafter. */
const FROM_WORDS = ["rule", "own_signal", "own_signal_2", "own_signal_3", "own_weight", "own_weight_2", "own_weight_3", "universe", "universe_list_id", "schedule", "trade_day", "market_filter"];
/** The list the address asks for is not here (R44-WEB-4): on its way, not readable, or gone. Nothing starts without it and without a word. */
export const noListYet = (asked: string | null | undefined, from: unknown, lib: { fetchStatus: string; isError: boolean }) => (!asked || from ? null : lib.fetchStatus === "fetching" ? "wait" : lib.isError || lib.fetchStatus === "paused" ? "failed" : "gone");
export const NO_LIST = {
  wait: (l: string) => `Reading your list ${l}…`,
  failed: (l: string) => `Your list ${l} could not be read, so no rule is started from it.`,
  gone: (l: string) => `Your list ${l} is not saved here any more.`,
} as const;
export const IDEA = { label: "Say your idea in a sentence", hint: "Calm stocks near their high, sell if one drops 8%", go: "Fill in the steps for me", busy: "Filling in the steps…",
  note: `You check and change every step before anything is saved. ${NAME} takes a stop or a gain only from the numbers you type.`,
  start: "Every step starts filled in with safe numbers. Change what you like, skip the rest." } as const;

export interface Start { settings: Settings; name: string | null; /** what the idea asked for and this did not set, in words */ left?: string[] }
/** The settings of an idea, or why there are none. */
export async function ideaToStart(text: string, lists: Parameters<typeof draftFrom>[2]): Promise<Start | string> {
  const exits = exitsFromWords(text), rest = withoutExits(text);
  if (!rest) return { settings: exits, name: null };
  const raw = await rulesRpc.draftRule(rest);
  if (raw === null) return Object.keys(exits).length ? { settings: exits, name: null, left: [`“${rest}”`] } : DRAFTER_OFF;
  const a = draftFrom(raw, rest, lists);
  if (a.kind !== "draft") return a.kind === "refused" ? refusalWords(a.text) : "That could not be turned into steps. Try other words, or start from an empty rule.";
  const card = fromCard(normalise({ ...DEFAULT_FIELDS, filter: "index_trend", ...a.draft.fields }));
  const some = Object.fromEntries(Object.entries(card).filter(([k]) => FROM_WORDS.includes(k)));
  return { settings: { ...some, ...exits }, name: a.draft.name, left: figuresLeft(rest, a.draft.fields.enterN) };
}
/** "Start with your list": every start takes that list; what has a list of its own keeps it. An S&P 500 card on a list buys as a
 *  list card does (fromCard): its share of 500 stocks would be one or two of the list. */
export const onList = (s: Settings, list?: number): Settings => (list === undefined || s.universe !== undefined ? s : { ...s, universe: "list", universe_list_id: list });
export const ownList = (f: RuleFields) => f.universe === "list" && f.listId !== null;
export const cardOn = (f: RuleFields, list?: number): Settings => fromCard(list === undefined || ownList(f) ? f : { ...f, universe: "list", listId: list });
export const ideaError = (e: unknown) => said(e, `The steps could not be filled in: ${draftError(e)}. Nothing was saved.`);

/** A draft on this device from a start; returns its address. Nothing is saved or started. */
export function startDraft(caps: Capabilities, settings: Settings, name: string | null, left: string[] = [], card = false): string {
  const key = newKey(), s = readable(caps, settings), missed = dropped(caps, settings);
  if (s.universe === "list" && !waysOpen(caps).list) { delete s.universe; delete s.universe_list_id; missed.push(LIST_WORD); }
  // a name that promises signals or a list the rule does not have is not kept: it gets one from what it does
  keepDraft({ key, id: null, base: null, name: (settings.rule === "own_rule" && s.rule !== "own_rule" && missed.length) || missed.includes(LIST_WORD) ? null : name, settings: s, step: "stocks", seen: 1, missed: [...new Set(missed)], left, card });
  return draftPath(key, "stocks");
}
/** The change to a saved rule that is not saved yet: a draft that says what is stored anyway is none. */
export function unfinished(caps: Capabilities, p: ProfileDetail): Draft | null {
  const d = draftOf(editKey(p.id));
  return d && ((d.name ?? p.name) !== p.name || changed(caps, effective(caps, d.settings), effective(caps, p.settings)).length > 0) ? d : null;
}
/** A saved rule's settings (or an earlier version's) opened for a change, or as a copy; returns the address. Saving makes the
 *  next version, so nothing is ever overwritten. */
export function openSettings(p: ProfileDetail, settings: Settings, step: StepId, copy: boolean): string {
  const key = copy ? newKey() : editKey(p.id);
  keepDraft({ key, id: copy ? null : p.id, base: copy ? null : p.version, name: copy ? `${p.name} copy`.slice(0, 40) : p.name, settings, step, seen: STEPS.length });
  return copy ? draftPath(key, step) : editPath(p.id, step);
}
