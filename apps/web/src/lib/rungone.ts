// The run on the screen is no longer the one in progress, as a refused command showed (migration 0110), and the list of runs
// still can't be read, so the page cannot tell which run is. Safety's controls then make way for what stands in for them, which
// names no run and says so: a sale must never stay blocked because something could not be read. Not in the first load. Tests:
// audit8r3.dom.test.tsx, and the phone's audit8r3.test.tsx and runname.test.tsx.
import { type QueryClient, notifyManager, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";
import { runChanged } from "./runrefusal";

const listOf = (qc: QueryClient) => qc.getQueryState(["runs"]);
/** `read`: the answer of the list that was on the screen then; a later answer ends it. */
let gone: { run: number; read: number } | null = null;
const heard = new Set<() => void>();

/** The server or the engine said that `run` is not the run in progress. */
export function noteRunGone(qc: QueryClient, run: number) {
  gone = { run, read: listOf(qc)?.dataUpdatedAt ?? 0 };
  heard.forEach((f) => f());
}
/** The same from a refused command's error; any other error changes nothing. */
export const noteRefused = (qc: QueryClient, e: unknown, run: number | null | undefined) => { if (run && runChanged(e)) noteRunGone(qc, run); };

export function useRunGone(run: { id: number } | null): boolean {
  const qc = useQueryClient(), id = run?.id;
  const listen = useCallback((f: () => void) => {
    const off = qc.getQueryCache().subscribe(notifyManager.batchCalls(f));
    heard.add(f);
    return () => { off(); heard.delete(f); };
  }, [qc]);
  const now = () => { const list = listOf(qc); return !!gone && gone.run === id && list?.status === "error" && list.dataUpdatedAt === gone.read; };
  return useSyncExternalStore(listen, now, () => false);
}
