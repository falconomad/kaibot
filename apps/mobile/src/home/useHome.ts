// Home's answers: kb_runs (the run on screen, chosen as the web's Shell does), kb_overview, kb_book and
// kb_equity_series, under the web's cache keys (packages/shared/src/queryKeys.ts).
import { useQuery } from "@tanstack/react-query";
import { defaultRun } from "@kaibot/shared/derive";
import { qk } from "@kaibot/shared/queryKeys";
import type { KbApi } from "@kaibot/shared/kbapi";

export function useHome(kb: KbApi) {
  const runs = useQuery({ queryKey: qk.runs(), queryFn: kb.runs, refetchInterval: 60_000 });
  const run = runs.data ? defaultRun(runs.data) : undefined;
  const paper = run?.kind === "paper";
  const overview = useQuery({ queryKey: qk.overview(run?.id), queryFn: () => kb.overview(run!.id), enabled: !!run, refetchInterval: 30_000 });
  const book = useQuery({ queryKey: qk.book(run?.id), queryFn: () => kb.book(run!.id), enabled: paper, refetchInterval: 300_000 });
  const series = useQuery({ queryKey: qk.equitySeries(run?.id), queryFn: () => kb.equitySeries(run!.id), enabled: paper, retry: false });
  const refetch = () => Promise.all([runs.refetch(), overview.refetch(), book.refetch(), series.refetch()]);
  return { runs, run, overview, book, series, refetch };
}
