// W4-04 (#1187): a halt the engine no longer holds after a restart. The engine keeps a kill such as `engine_errors`
// in its process memory and writes `halt_cleared` only after clean ticks in the same process; a restart drops the kill
// and (until the backend fix, #1190) writes nothing. Without this the header said "Selling only — halt: Repeated
// engine errors (needs you)" all day while the restarted engine reported `trading_state: active` and bought.
// Pure, first-load safe (no page modules).
import type { Halt, Heartbeat } from "./api";
import type { HealthEvent } from "./journalstop";
import { engineBlock } from "./entryblock";
import { haltTone } from "./experiment";

const t = (iso: string | null | undefined) => (iso ? new Date(iso).getTime() : NaN);

/** A later `halt_cleared` of the halt's kind ended it (lib/healthwords.clearedAt says the same of a row there). Here and not in
 *  lib/tradingstate.ts, so that the shell's first load (lib/shellstate.ts) does not carry the whole trading line (round 16). */
export const haltCleared = (h: Pick<Halt, "kind" | "ts">, events: Pick<HealthEvent, "type" | "ts" | "payload">[] | null | undefined) =>
  (events ?? []).some((e) => e.type === "halt_cleared" && (e.payload as { kind?: unknown } | null | undefined)?.kind === h.kind && t(e.ts) > t(h.ts));

/** Codes of an active engine that are no halt's hold: the market filter (carried buys wait), and the holds the engine
 *  only reports while nothing else is in force (engine/state.py REPORTED_HOLDS). The state line names them itself. */
const NO_HALT: readonly (string | null)[] = [null, "market_filter_off", "account_restricted", "shorting_on", "rule_pause"];

/** True when the engine started again after the halt and its heartbeat since that start says it is active with no
 *  block of a halt: the engine's own word that no halt stops it, newer than the halt. A planned end (book line, retired
 *  rule) and the watchdog / dead-man notes are not halts a restart ends. */
export function endedByRestart(h: Pick<Halt, "kind" | "ts">, events: Pick<HealthEvent, "type" | "ts">[] | undefined,
  beat: Pick<Heartbeat, "ts" | "detail"> | null | undefined): boolean {
  if (!beat || haltTone(h.kind) !== "breach") return false;
  const halted = t(h.ts);
  if (!Number.isFinite(halted)) return false;
  const start = Math.max(-Infinity, ...(events ?? []).filter((e) => e.type === "engine_start").map((e) => t(e.ts)).filter(Number.isFinite));
  if (!(start > halted) || !(t(beat.ts) > start)) return false;
  const eb = engineBlock(beat.detail);
  return eb.state === "active" && eb.reported && NO_HALT.includes(eb.code);
}
