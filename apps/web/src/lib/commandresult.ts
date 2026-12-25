// What became of a command that was queued (migration 0110, kb_command_result): the engine looks at the run again when it
// takes the command, and its no must reach the page that sent it. Asked for only while the page waits. Shared by Safety's
// controls and the level change, on the web and the phone. Tests: runname.dom.test.tsx, runrefusal.test.ts.
import { useQuery } from "@tanstack/react-query";
import { NAME } from "../brand/brand";
import { api, type CommandResult } from "./api";
import { whyRefused } from "./runrefusal";

const SOON_MS = 5_000, LATER_MS = 60_000, SOON_FOR_MS = 2 * 60_000;
export const FAILED = `${NAME} had a problem with this command and may not have finished it. Check what is shown now, then press again if it is still needed.`;
export const PAUSED_OTHER = "Buying was paused, but for another run than the one this page showed. Check the run shown now, and resume buying if you did not mean it.";

export interface Outcome { /** the engine is done with it */ settled: boolean; /** it was refused, or failed */ no: string | null; /** it was done, on another run */ other: string | null }
export function outcomeOf(r: CommandResult | null | undefined): Outcome {
  if (!r || r.state === "waiting" || r.state === "unknown") return { settled: false, no: null, other: null };
  return { settled: true, no: r.state === "refused" ? `Not done: ${whyRefused(r.reason)}.` : r.state === "failed" ? FAILED : null,
    other: r.state === "done" && r.kind === "pause" && r.run_changed === true ? PAUSED_OTHER : null };
}

/** `sent`: the command's key and when it was answered; null: none is waited for. */
export function useOutcome(sent: { key: string; at: number } | null): Outcome {
  const q = useQuery({ queryKey: ["command_result", sent?.key], queryFn: () => api.commandResult(sent!.key), enabled: !!sent, retry: false, staleTime: SOON_MS,
    // null: a server without the function; unknown: no such command. Neither changes by asking again
    refetchInterval: (x) => (x.state.data === null || x.state.data?.state === "unknown" || outcomeOf(x.state.data).settled ? false : Date.now() - (sent?.at ?? 0) < SOON_FOR_MS ? SOON_MS : LATER_MS) });
  return outcomeOf(sent ? q.data : null);
}
