// What the tab pages and the pages under them ask for on their first visit, asked once at an idle moment after the first
// screen, so a page opened for the first time shows its figures at once instead of a skeleton. The same keys and
// functions as the pages' own queries (warm.test.ts holds them together): the answers land in the shared cache, keep the
// time they were read at, and a page still asks again when its answer is older than its own limit. Nothing here decides
// what is shown, and a failed read is silent: the page asks itself and shows its own error.
// A chunk of its own (main.tsx), never in the first load.
import type { QueryClient } from "@tanstack/react-query";
import { PK, profilesRpc } from "../profiles/rpc";
import { api } from "./api";
import { readDeadmanState } from "./deadman";
import { MIN } from "./poll";
import { TRADES_PAGE } from "./portfolioview";
import { library } from "./rulesApi";
import { startRun } from "./startup";

const quiet = { retry: false } as const;

/** The three tabs' own answers (Portfolio, Rules, Safety). Settles when all have answered or failed. */
export async function warmTabs(qc: QueryClient): Promise<void> {
  const run = startRun();
  await Promise.allSettled([
    qc.prefetchQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000, ...quiet }),
    qc.prefetchQuery({ queryKey: ["deadman_state"], queryFn: () => api.deadmanState().then(readDeadmanState), ...quiet }),
    ...(run?.paper ? [qc.prefetchQuery({ queryKey: ["md-plan", run.id], queryFn: () => api.multidayPlan(run.id), ...quiet })] : []),
  ]);
}

/** At most once in 4 minutes per answer: a page opened later than its own limit asks again anyway. */
const below = { retry: false, staleTime: 4 * MIN } as const;

/** The answers of the pages one tap below the tab on screen, asked when that tab is shown. */
export function warmBelow(qc: QueryClient, tab: string): void {
  const run = startRun();
  if (tab === "/positions" && run?.paper) {
    void qc.prefetchInfiniteQuery({ queryKey: ["tape", run.id], queryFn: ({ pageParam }: { pageParam?: string }) => api.tape(run.id, TAPE_PAGE, pageParam),
      initialPageParam: undefined as string | undefined, getNextPageParam: () => undefined, ...below });
    // Closed, its first page (lib/usePortfolio)
    void qc.prefetchQuery({ queryKey: ["trades", run.id, 0], queryFn: () => api.trades(run.id, TRADES_PAGE, 0), ...below });
    void qc.prefetchQuery({ queryKey: ["md-sold", run.id, 50], queryFn: () => api.bookClosed(run.id, 50), ...below });
  } else if (tab === "/rule/rules") {
    void qc.prefetchQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, ...below });
    if (run) void qc.prefetchQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), ...below });
  } else if (tab === "/more" && run?.paper) {
    void qc.prefetchQuery({ queryKey: ["md-sold", run.id, 200], queryFn: () => api.bookClosed(run.id, 200), ...below });
  }
}
/** Activity's page size (pages/Activity.tsx PAGE). */
const TAPE_PAGE = 100;
