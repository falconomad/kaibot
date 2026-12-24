// Which pause or resume waits for the engine, and what the main button then says and sends. Apart from the other words of the
// two controls (lib/controlwords.ts), which the first screen does not need: this part is in the first load
// (lib/commandstate.ts). Tests: controlwords.test.ts.
import type { Overview } from "./api";

/** The newest pause or resume that the engine has not applied yet (null: none). The engine applies the queue in the
 *  order it was sent (engine/commands.py, `order=id.asc`), one after the other in one pass, so the newest of the pair
 *  is the state the run ends up in. */
export function lastPauseCommand(pending: Overview["pending_commands"]): Overview["pending_commands"][number] | null {
  const mine = pending.filter((p) => p.kind === "pause" || p.kind === "resume");
  if (!mine.length) return null;
  return mine.reduce((a, b) => (Date.parse(b.ts) >= Date.parse(a.ts) ? b : a));
}

/** What the main button says while its command waits for the engine. */
export const SENT_LABEL = { pause: "Pause sent", resume: "Resume sent" } as const;

/** #2119: a resume was sent, and nothing read since says what became of it. */
export const MAYBE_PAUSED = "buying may be paused or on", PAUSED_OR_ON = `A resume was asked for: ${MAYBE_PAUSED}`;

/** Takes back a resume, waiting or of unknown outcome. */
export const STAY_PAUSED = "Stay paused (take back the resume)";

export interface PauseControl {
  /** the command the button sends */ kind: "pause" | "resume";
  label: string;
  /** true: the button takes back a pause or resume that is still waiting for the engine */ takesBack: boolean;
}

/** W6-1 (#1575): the pause button follows the state the run is headed for, not only the state it is in. While a
 *  resume waits for the engine, the button sends a pause ("Stay paused"): there is no cancel for a queued command
 *  (kb_command), but the engine applies both in order in one pass, so the run stays paused and buys nothing between
 *  them. The same for a waiting pause ("Keep buying"). */
export function pauseControl(o: { paused: boolean; pending: Overview["pending_commands"] }): PauseControl {
  const last = lastPauseCommand(o.pending);
  const headedPaused = last ? last.kind === "pause" : o.paused;
  const takesBack = !!last && headedPaused !== o.paused;
  if (headedPaused) return { kind: "resume", label: takesBack ? "Keep buying (take back the pause)" : "Resume buying", takesBack };
  return { kind: "pause", label: takesBack ? STAY_PAUSED : "Pause buying", takesBack };
}
