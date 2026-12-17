// P7-1 (#1632): a cold start asked kb_claim_owner, then kb_runs, then kb_overview (with kb_book and kb_health), then
// kb_trades, each waiting for the one before: four round trips before the pot. Every kb_* RPC checks the owner on the
// server, so nothing is gained by waiting: as soon as a session is known (and needs no two-factor code), the shell's
// first questions are asked at the same moment as the ownership check:
// - kb_runs always;
// - for the run this device last showed (or the one picked in the run menu, `kb.run`): its overview, and for a paper
//   run its book, its pot line (kb_equity_series) and kb_health;
// - with no run remembered (a first visit on this device), the same four for the run the shell will show, as soon as
//   kb_runs answers: the pot line is then asked with the overview, not after it.
// The answers land in the same cache keys, with the same functions, that the shell and Home read (components/Shell.tsx,
// components/useBook.ts), so their own queries find them and ask nothing more. Nothing here decides what is shown: a
// non-owner's answers are refused by the server and dropped with the rest at sign-out (lib/session.ts).
import type { QueryClient } from "@tanstack/react-query";
import { api, type Run } from "./api";
import { STALE } from "./poll";
import { defaultRun } from "./derive";

/** The run this device showed last, and whether it is a paper run (kept so the next start can ask for its data at once). */
export const SEEN_KEY = "kb.run.seen";

type Seen = { id: number; paper: boolean };

const read = (k: string): string | null => { try { return localStorage.getItem(k); } catch { return null; } };

/** The run to ask for at start: the one picked in the run menu if any, else the one shown last; `paper` only when known. */
export function startRun(): Seen | null {
  let seen: Seen | null = null;
  try {
    const s = JSON.parse(read(SEEN_KEY) ?? "null") as Seen | null;
    if (s && Number.isInteger(s.id) && s.id > 0) seen = { id: s.id, paper: s.paper === true };
  } catch { /* a damaged record: ask for the runs only */ }
  const picked = Number(read("kb.run")) || null;
  if (picked && picked !== seen?.id) return { id: picked, paper: false };
  return seen;
}

/** Ask, in parallel with the ownership check, what the shell and Home ask first. Same keys and functions as theirs. */
export function prefetchStart(qc: QueryClient, run: Seen | null = startRun()): void {
  const runs = qc.prefetchQuery({ queryKey: ["runs"], queryFn: api.runs });
  if (run) return prefetchRun(qc, run);
  void runs.then(() => {
    const first = defaultRun(qc.getQueryData<Run[]>(["runs"]) ?? []);
    if (first) prefetchRun(qc, { id: first.id, paper: first.kind === "paper" });
  });
}

function prefetchRun(qc: QueryClient, run: Seen): void {
  void qc.prefetchQuery({ queryKey: ["overview", run.id], queryFn: () => api.overview(run.id) });
  if (!run.paper) return;
  void qc.prefetchQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), staleTime: STALE.daily });
  void qc.prefetchQuery({ queryKey: ["equity_series", run.id], queryFn: () => api.equitySeries(run.id), staleTime: STALE.daily });
  void qc.prefetchQuery({ queryKey: ["health"], queryFn: api.health });
}

/** Remember the run whose overview the shell last received, so the next start can ask for it with the runs. */
export function rememberSeen(qc: QueryClient): () => void {
  return qc.getQueryCache().subscribe((e) => {
    if (e.type !== "updated" || e.action.type !== "success") return;
    const [k, id] = e.query.queryKey as [string, unknown];
    if (k !== "overview" || typeof id !== "number") return;
    const run = (qc.getQueryData<Run[]>(["runs"]) ?? []).find((r) => r.id === id);
    if (!run) return;
    try { localStorage.setItem(SEEN_KEY, JSON.stringify({ id, paper: run.kind === "paper" } satisfies Seen)); } catch { /* full or blocked */ }
  });
}
