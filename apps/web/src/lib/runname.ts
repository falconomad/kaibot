// A command names the run it is meant for (migrations 0110, 0111): what is sent as that name, and how a refusal because of the
// run is known. Part of the first load (lib/apiCore.ts, lib/commandstore.ts): the words of the refusals are in
// lib/runrefusal.ts, which only the pages that need them load. Pure: runrefusal.test.ts.
type Coded = { code?: unknown; hint?: unknown } | null;
/** The server refused this command for good (KB412): its key is dead, and the run on the screen is read again. */
export const runRefused = (e: unknown): boolean => (e as Coded)?.code === "KB412";
/** The key belongs to another command: an earlier press may have arrived, whatever this one's answer. */
export const keyUsed = (e: unknown): boolean => runRefused(e) && (e as Coded)?.hint === "key_used";
/** The same no from the app itself, before anything is sent. */
export const unreadableRun = () => Object.assign(new Error("the run is not known"), { code: "KB412", hint: "run_unreadable" });

export const isRunId = (v: unknown): v is number => Number.isSafeInteger(v) && (v as number) > 0;
/** The payload that names the run on the screen. Without one nothing is named: never null, never a guess. */
export const forRun = (id: number | null | undefined): { expected_run?: number } => (isRunId(id) ? { expected_run: id } : {});

/** What a new main run replaces: the run shown as current, or "none" when the page shows that there is none. */
export type Replaces = number | "none";
