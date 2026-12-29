// W6-7 (#1581): the Safety page's checks have three states, not two. "ok" only when the fact is known and fresh,
// "problem" when it is known to be wrong, "unknown" when the page cannot tell (never connected, the field not sent,
// the check-in old), and "asleep" for a process that is off while the market is closed (nothing trades then): the same rule the
// engine's own row uses (Shell's engineChip `asleep`). Pure: unit-tested in safetychecks.test.ts.
import { NAME } from "../brand/brand";
import { accountUnread } from "./accountread";
import type { StopFacts } from "./stopfacts";

export type CheckState = "ok" | "problem" | "unknown" | "asleep";
export interface Check { state: CheckState; line: string; /** another word for the state than the state's own */ word?: string; /** not reported in this minute (busyBeat) */ busy?: boolean }

/** R16-APP-1: while its orders go out, and while it sells everything, the engine's check-ins carry less than the usual one (the engine
 *  before 28 Dec 2026 leaves out the account, the comparison with the broker and the experiments). What such a check-in lacks is
 *  not reported in this minute: never a finding, and never "not known" as an alarm. The words that follow "while"; null: a usual one. */
export const busyBeat = (detail: Record<string, unknown> | null | undefined): string | null =>
  detail?.state === "sending" ? "orders go out" : detail?.state === "flattening" ? `${NAME} sells` : null;

/** A heartbeat older than this is not "now": the engine checks in every few seconds, the backup guard every few. */
export const FRESH_S = { engine: 90, watchdog: 60 } as const;

/** The backup guard's heartbeat states that mean it is doing its job (engine/watchdog.py `_beat`). */
const GUARD_OK = new Set(["watching", "waiting", "ok", "market_closed"]);

/** "Paper account": clean only when a fresh engine heartbeat says `account_clean: true`. */
export function accountCheck(o: { beat: { ts: string; detail?: Record<string, unknown> | null } | undefined; ageS: number | null;
  asleep: boolean; at?: string | null; events?: Parameters<typeof accountUnread>[1] }): Check {
  const d: Record<string, unknown> = o.beat?.detail ?? {};
  const v = d.account_clean;
  if (!o.beat) return { state: "unknown", line: `Not known: ${NAME} has not connected` };
  if (accountUnread(d, o.events)) return { state: "unknown", line: "Could not be read; no new buys until it can" };
  const held = d.entry_block;
  if (held === "account_restricted" || held === "shorting_on") return { state: "unknown", word: held === "shorting_on" ? "Shorting on" : "Restricted", line: held === "shorting_on" ? "Shorting is on, so no new buys" : "Alpaca restricts it, so no new buys" };
  if (v === false) return { state: "problem", line: `Has positions or orders ${NAME} didn't place` };
  const busy = v === undefined && o.ageS !== null && o.ageS <= FRESH_S.engine ? busyBeat(d) : null;
  if (busy) return { state: "asleep", busy: true, line: `Not reported while ${busy}` };
  if (v !== true) return { state: "unknown", line: `Not known: ${NAME} does not report it` };
  const fresh = o.ageS !== null && o.ageS <= FRESH_S.engine;
  if (fresh) return { state: "ok", line: "Clean" };
  const when = o.at ? `, ${o.at}` : "";
  return o.asleep ? { state: "asleep", line: `Clean at ${NAME}'s last check-in${when}` }
    : { state: "unknown", line: `Not known now: clean at ${NAME}'s last check-in${when}` };
}

/** "Backup guard": ok when its heartbeat is fresh and its state is a working one; asleep (grey) when it is quiet while
 *  the engine is off outside market hours; a problem when it is quiet while the engine should run, or reports another state. */
export function guardCheck(o: { beat: { ts: string; detail?: Record<string, unknown> | null } | undefined; ageS: number | null;
  asleep: boolean; ageText: string | null; stateWord: (v: unknown) => string }): Check {
  if (!o.beat) return o.asleep ? { state: "asleep", line: `not reporting · ${NAME} is not running either` } : { state: "problem", line: "not reporting" };
  const raw = (o.beat.detail ?? {}).state ?? "watching";
  const word = o.stateWord(raw).toLowerCase();
  const age = o.ageText ? ` · ${o.ageText}` : "";
  const fresh = o.ageS !== null && o.ageS <= FRESH_S.watchdog;
  if (!fresh) return o.asleep ? { state: "asleep", line: `not running, like ${NAME}${age}` } : { state: "problem", line: `quiet${age}` };
  if (typeof raw !== "string" || !GUARD_OK.has(raw)) return { state: "problem", line: `${word}${age}` };
  return { state: "ok", line: `${word}${age}` };
}

/** "Stop orders": what the stocks held have at the broker now, from the book's own stop state. Null when the book is not
 *  read or nothing is held. A rule tested without stop orders keeps none, and no emergency stop is placed for it either
 *  (engine/failsafe.wants_stop): that is "Not in use", never "4 of 4 have one". */
export function stopsCheck(f: StopFacts): (Check & { sub?: string }) | null {
  if (!f.known || f.n === 0) return null;
  const n = f.n - f.byDesign.length;
  if (f.missing.length) return { state: "problem", line: `${f.missing.length} of ${n} stock${n === 1 ? "" : "s"} should have one and ${f.missing.length === 1 ? "has" : "have"} none` };
  if (f.rearming.length) return { state: "unknown", line: `${f.rearming.length} being placed again`, word: "Being placed" };
  if (n === 0) return { state: "asleep", word: "Not in use", ...(f.prices ? { line: "This rule uses no stop orders: it checks its own prices after each close", sub: "This rule checks its prices after each close" }
    : { line: "This rule uses no stops: it sells by its list" }) };
  return { state: "ok", line: `${f.resting.length} of ${n} stock${n === 1 ? "" : "s"} have one${f.byDesign.length ? "; the others' rule uses none" : ""}` };
}
