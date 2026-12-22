// W6-7 (#1581): the Safety page's checks have three states, not two. "ok" only when the fact is known and fresh,
// "problem" when it is known to be wrong, "unknown" when the page cannot tell (never connected, the field not sent,
// the check-in old), and "asleep" for a process that is off by design (the Mac's night, the weekend): the same rule the
// engine's own row uses (Shell's engineChip `asleep`). Pure: unit-tested in safetychecks.test.ts.
import { NAME } from "../brand/brand";
import type { StopFacts } from "./stopfacts";

export type CheckState = "ok" | "problem" | "unknown" | "asleep";
export interface Check { state: CheckState; line: string }

/** The dot's colour and the word a screen reader hears, per state. */
export const CHECK_DOT: Record<CheckState, string> = { ok: "var(--up)", problem: "var(--down)", unknown: "var(--warn)", asleep: "var(--text-3)" };
export const CHECK_WORD: Record<CheckState, string> = { ok: "OK", problem: "Problem", unknown: "Not known", asleep: "Asleep" };

/** A heartbeat older than this is not "now": the engine checks in every few seconds, the backup guard every few. */
export const FRESH_S = { engine: 90, watchdog: 60 } as const;

/** The backup guard's heartbeat states that mean it is doing its job (engine/watchdog.py `_beat`). */
const GUARD_OK = new Set(["watching", "waiting", "ok", "market_closed"]);

/** "Paper account": clean only when a fresh engine heartbeat says `account_clean: true`. */
export function accountCheck(o: { beat: { ts: string; detail?: Record<string, unknown> | null } | undefined; ageS: number | null;
  asleep: boolean; at?: string | null }): Check {
  const d = o.beat?.detail ?? {};
  const v = (d as Record<string, unknown>).account_clean;
  if (!o.beat) return { state: "unknown", line: `Not known: ${NAME} has not connected` };
  if (v === false) return { state: "problem", line: `Has positions or orders ${NAME} didn't place` };
  if (v !== true) return { state: "unknown", line: `Not known: ${NAME} does not report it` };
  const fresh = o.ageS !== null && o.ageS <= FRESH_S.engine;
  if (fresh) return { state: "ok", line: "Clean" };
  const when = o.at ? `, ${o.at}` : "";
  return o.asleep ? { state: "asleep", line: `Clean at ${NAME}'s last check-in${when}` }
    : { state: "unknown", line: `Not known now: clean at ${NAME}'s last check-in${when}` };
}

/** "Backup guard": ok when its heartbeat is fresh and its state is a working one; asleep (grey) when it is quiet while
 *  the engine is asleep by design; a problem when it is quiet while the engine should run, or reports another state. */
export function guardCheck(o: { beat: { ts: string; detail?: Record<string, unknown> | null } | undefined; ageS: number | null;
  asleep: boolean; ageText: string | null; stateWord: (v: unknown) => string }): Check {
  if (!o.beat) return o.asleep ? { state: "asleep", line: `not reporting · asleep with ${NAME}` } : { state: "problem", line: "not reporting" };
  const raw = (o.beat.detail ?? {}).state ?? "watching";
  const word = o.stateWord(raw).toLowerCase();
  const age = o.ageText ? ` · ${o.ageText}` : "";
  const fresh = o.ageS !== null && o.ageS <= FRESH_S.watchdog;
  if (!fresh) return o.asleep ? { state: "asleep", line: `asleep with ${NAME}${age}` } : { state: "problem", line: `quiet${age}` };
  if (typeof raw !== "string" || !GUARD_OK.has(raw)) return { state: "problem", line: `${word}${age}` };
  return { state: "ok", line: `${word}${age}` };
}

/** "Stop orders": what the stocks held have at the broker now, from the book's own stop state. Null when the book is not
 *  read or nothing is held. A rule tested without stop orders keeps none, and no emergency stop is placed for it either
 *  (engine/failsafe.wants_stop): that is "Not in use", never "4 of 4 have one". */
export function stopsCheck(f: StopFacts): (Check & { word?: string }) | null {
  if (!f.known || f.n === 0) return null;
  const n = f.n - f.byDesign.length;
  if (f.missing.length) return { state: "problem", line: `${f.missing.length} of ${n} stock${n === 1 ? "" : "s"} should have one and ${f.missing.length === 1 ? "has" : "have"} none` };
  if (f.rearming.length) return { state: "unknown", line: `${f.rearming.length} being placed again`, word: "Being placed" };
  if (n === 0) return { state: "asleep", line: "This rule uses no stops: it sells by its list", word: "Not in use" };
  return { state: "ok", line: `${f.resting.length} of ${n} stock${n === 1 ? "" : "s"} have one${f.byDesign.length ? "; the others' rule uses none" : ""}` };
}
