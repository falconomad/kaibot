// What a page says when the server or the engine refuses a command because of the run it names (migrations 0110, 0111;
// lib/runname.ts). Not in the first load. Pure: runrefusal.test.ts.
import { NAME } from "../brand/brand";
import { runRefused } from "./runname";

/** The refusals in words, for the middle of a sentence ("Not done: …", "The run was not started: …"). Never the code. */
const WHY: Record<string, string> = {
  run_changed: "the run on this screen is no longer the one in progress. Check the run shown now, then press again if you still want this",
  run_unreadable: `${NAME} could not tell which run this is for. Check the run shown now, then press again`,
  run_waiting: "another new run is already waiting to start. Wait until it has started, then decide again",
  key_used: "this press was mixed up with an earlier one. Check what is shown now, then press again if it is still needed",
  too_old: `it waited too long before ${NAME} could take it. Press again if you still want this`,
};
const OTHER = `${NAME} refused it. Check what is shown now, then press again if you still want this`;
export const whyRefused = (reason: unknown): string => (typeof reason === "string" && Object.hasOwn(WHY, reason) ? WHY[reason] : OTHER);


/** "Not done: …" for such a refusal; null for anything else. */
export const refusedWords = (e: unknown): string | null => (runRefused(e) ? `Not done: ${whyRefused((e as { hint?: unknown }).hint)}.` : null);
