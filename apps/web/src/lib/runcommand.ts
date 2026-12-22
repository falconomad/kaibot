// A command names the run on the screen (`expected_run`, migration 0110, #1984; the contract: docs/api/commands.md), so a
// page that is a moment behind never resumes, sells or changes the level of another run. A page without a run id leaves the
// key out: then the command is for the run that is current, as before, and Sell everything can always be sent (#1974).
import { NAME } from "../brand/brand";
import type { CommandKind } from "./api";

export interface CommandAnswer { queued: boolean; run_checked?: boolean; run_changed?: boolean; current_run?: number | null }
/** public.kb_command_result(p_idem): what became of a command that was queued. */
export interface CommandResult { state: "unknown" | "waiting" | "done" | "refused" | "failed"; reason?: "run_changed" | "run_unreadable" | "other" | null; message?: string | null; current_run?: number | null; run_changed?: boolean }

/** The payload with the run's id, only when it is a positive whole number: null or anything else would be refused. */
export const forRun = (payload: Record<string, unknown> | undefined, id: unknown): Record<string, unknown> | undefined =>
  (typeof id === "number" && Number.isSafeInteger(id) && id > 0 ? { ...payload, expected_run: id } : payload);

const hintOf = (e: unknown) => { const x = e as { code?: string; hint?: string | null } | null; return x?.code === "KB412" ? x.hint ?? "" : ""; };
export const RUN_WORDS = {
  changed: "Not sent: another run is the current one now. Nothing was changed. Load the page again to see it.",
  unreadable: `Not sent: which run is the current one can't be read right now. Nothing was changed. Try again in a moment.`,
  taken: "Not sent: the page's key was used before. Nothing new was sent. Press again.",
  pausedOther: "This paused the run that is current now, not the one you had open.",
  lateChanged: `${NAME} did not carry it out: by then another run was the current one. Nothing was changed.`,
  lateUnreadable: `${NAME} did not carry it out: it could not read which run was meant. Nothing was changed. Try again.`,
  lateOther: (m: string | null | undefined) => `${NAME} did not carry it out${m ? `: ${m.replace(/[.\s]+$/, "")}` : ""}.`,
} as const;
/** The server's refusal in words, or null for another error. */
export function runRefusal(e: unknown): string | null {
  const h = hintOf(e);
  return h === "run_changed" ? RUN_WORDS.changed : h === "run_unreadable" ? RUN_WORDS.unreadable : h === "key_used" ? RUN_WORDS.taken : null;
}
/** What the page says once the engine answered: only when something else happened than what was pressed. */
export function resultWords(kind: CommandKind | null, r: CommandResult | null | undefined): string | null {
  if (!r) return null;
  if (r.state === "refused") return r.reason === "run_changed" ? RUN_WORDS.lateChanged : r.reason === "run_unreadable" ? RUN_WORDS.lateUnreadable : RUN_WORDS.lateOther(r.message);
  if (r.state === "failed") return RUN_WORDS.lateOther(r.message);
  return kind === "pause" && r.state === "done" && r.run_changed ? RUN_WORDS.pausedOther : null;
}

/** Send it once. A key that already belongs to another command is dropped and the same press goes again with a new one,
 *  once: nothing was queued under the old one. `make(renew)` gives the intent's key. */
export async function sendForRun(send: (kind: CommandKind, payload: Record<string, unknown> | undefined, idem: string) => Promise<CommandAnswer>,
  o: { kind: CommandKind; payload?: Record<string, unknown>; run: unknown; key: (renew: boolean) => string }): Promise<CommandAnswer & { idem: string }> {
  const payload = forRun(o.payload, o.run), first = o.key(false);
  try { return { ...await send(o.kind, payload, first), idem: first }; } catch (e) {
    if (hintOf(e) !== "key_used") throw e;
    const again = o.key(true);
    return { ...await send(o.kind, payload, again), idem: again };
  }
}
