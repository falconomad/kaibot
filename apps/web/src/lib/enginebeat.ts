// Is the engine there, and has it read a command? Apart from startstate.ts (the words about a new run, which come with
// Home's lower part), because the first load needs only this much.
import type { Overview } from "./api";
import { serverNow } from "./serverclock"; // #886 (W-12): heartbeat ages on the database's clock

export const ENGINE_FRESH_S = 90; // the engine chip's limit (Shell.engineChip)

export function engineOnline(o: Pick<Overview, "heartbeat"> | undefined, now = serverNow()): boolean {
  const beat = o?.heartbeat.find((h) => h.process === "engine");
  if (!beat?.ts) return false;
  const t = Date.parse(beat.ts);
  return Number.isFinite(t) && (now - t) / 1000 <= ENGINE_FRESH_S && beat.detail?.state !== "stopped";
}

/** M9 1.2 (#525): the engine reads the commands about every 10 seconds and leaves "Flatten and stop", or a new run
 *  that sells the old one first, unapplied until every position is sold. A command still unapplied while the engine
 *  has checked in SEEN_AFTER_S or more after it was written is one the engine has read and is working on; the
 *  overview carries no other sign of it (the engine's `command_waiting` event is in kb_health only). */
export const SEEN_AFTER_S = 30;
export function commandSeen(o: Pick<Overview, "heartbeat"> | undefined, cmdTs: string, now = serverNow()): boolean {
  const b = o?.heartbeat.find((h) => h.process === "engine"), d = b?.detail as { state?: unknown; reason?: unknown } | null | undefined, beat = Date.parse(b?.ts ?? ""), sent = Date.parse(cmdTs);
  // R16-APP-1: or its check-in says that it is selling everything now (engine/flatten.py: `flattening`, reason `manual`)
  return engineOnline(o, now) && Number.isFinite(sent) && ((beat - sent) / 1000 >= SEEN_AFTER_S || (beat >= sent && d?.state === "flattening" && d.reason === "manual"));
}

/** "Flatten and stop" from the click to the run's end. */
export function flattenState(o: Pick<Overview, "heartbeat" | "pending_commands"> | undefined, now = serverNow()): "none" | "sent" | "waiting" | "engine_off" {
  const cmd = o?.pending_commands.find((p) => p.kind === "flatten_and_stop");
  if (!cmd) return "none";
  return !engineOnline(o, now) ? "engine_off" : commandSeen(o, cmd.ts, now) ? "waiting" : "sent";
}
