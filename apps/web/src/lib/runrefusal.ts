// What a page says when the server or the engine refuses a command because of the run it names (migrations 0110, 0111;
// lib/runname.ts). Not in the first load. Pure: runrefusal.test.ts.
import { NAME } from "../brand/brand";
import { isRunId, runRefused } from "./runname";

/** The refusals in words, for the middle of a sentence ("Not done: …", "The run was not started: …"). Never the code. */
const WHY: Record<string, string> = {
  run_changed: "the run on this screen is no longer the one in progress. Check the run shown now, then press again if you still want this",
  run_unreadable: `${NAME} could not tell which run this is for. Check the run shown now, then press again`,
  run_waiting: "another new run is already waiting to start. Wait until it has started, then decide again",
  key_used: "this press was mixed up with an earlier one. Check what is shown now, then press again if it is still needed",
  too_old: `it waited too long before ${NAME} could take it. Press again if you still want this`,
};
/** The same as run_changed, when the screen shows the next run by now. */
const BEFORE = "this was for the run before the one shown now, and that run is over. Press again if you want it for this run";
const OTHER = `${NAME} refused it. Check what is shown now, then press again if you still want this`;
/** `before`: the command named an older run than the one on the screen (isBefore). */
export const whyRefused = (reason: unknown, before = false): string => (before && reason === "run_changed" ? BEFORE : typeof reason === "string" && Object.hasOwn(WHY, reason) ? WHY[reason] : OTHER);
export const isBefore = (named: unknown, shown: unknown): boolean => isRunId(named) && isRunId(shown) && named < shown;
/** Refused because another run is in progress. */
export const runChanged = (e: unknown): boolean => runRefused(e) && (e as { hint?: unknown }).hint === "run_changed";

/** "Not done: …" for such a refusal; null for anything else. */
export const refusedWords = (e: unknown, before = false): string | null => (runRefused(e) ? `Not done: ${whyRefused((e as { hint?: unknown }).hint, before)}.` : null);
