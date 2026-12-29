// W4-04 (#1187): a halt the engine no longer holds after a restart. The engine keeps a kill such as `engine_errors`
// in its process memory and writes `halt_cleared` only after clean ticks in the same process; a restart drops the kill
// and (until the backend fix, #1190) writes nothing. Without this the header said "Selling only — halt: Repeated
// engine errors (needs you)" all day while the restarted engine reported `trading_state: active` and bought.
// Pure, first-load safe (no page modules).
import type { Halt, Heartbeat, Run } from "./api";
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

/** R17-APP-3: did kaibo pause this run after three daily stops, or did the owner? The newest of the engine's pause (its `run_paused` event
 *  or its `three_stops` halt, which is a halt of one day only) and of the owner's own pause or resume says so. `run.end_reason` keeps the
 *  engine's reason after a resume too, so alone it is no answer (null): neither is in the events, or they have not been read. */
export function pausedByStops(run: Pick<Run, "id" | "status" | "end_reason">, halts: readonly Pick<Halt, "kind" | "ts" | "run_id">[], events: readonly (Pick<HealthEvent, "type" | "ts"> & { run_id?: number | null })[] | null | undefined): boolean | null {
  if (run.status !== "paused") return false;
  const last = (x: readonly { ts: string; run_id?: number | null }[]) => Math.max(-Infinity, ...x.filter((e) => e.run_id == null || e.run_id === run.id).map((e) => t(e.ts)).filter(Number.isFinite));
  const of = (...types: string[]) => (events ?? []).filter((e) => types.includes(e.type));
  const stops = last([...halts.filter((h) => h.kind === "three_stops"), ...of("run_paused")]), owner = last(of("command_pause", "command_resume"));
  if (stops > -Infinity || owner > -Infinity) return stops > owner;
  return /daily stops since/i.test(run.end_reason ?? "") ? null : false;
}
