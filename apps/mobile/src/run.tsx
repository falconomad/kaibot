// The run on screen and what every page needs to know about it: the phone app's side of the web's Shell. The answers and
// their timing are the web's (lib/poll.ts), and so is the maths (lib/shellstate.ts shellFacts), so a halt, a limit or a
// lost connection reads the same on both. Pages read it with useRunCtx(), the same fields as on the web.
import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from "react";
import { AppState } from "react-native";
import { defaultRun } from "@kaibot/shared/derive";
import { dbUnreachable } from "@kaibot/shared/ownernotes";
import { overviewPollMs, poll, STALE } from "@kaibot/shared/poll";
import { serverNow } from "@kaibot/shared/serverclock";
import { type PageLink, type RunCtx, shellFacts } from "@kaibot/shared/shellstate";
import type { Snapshot } from "@kaibot/shared/snapshot";
import { type TradingState, tradingState } from "@kaibot/shared/tradingstate";
import type { Run } from "@kaibot/shared/types";
import { useOnline } from "./net";
import { api } from "./webapi";

export type { RunCtx } from "@kaibot/shared/shellstate";
type Facts = ReturnType<typeof shellFacts>;
/** The frame's own facts beside RunCtx: the header, the status strip, the halt bar and the tab bar read these. */
export interface Frame { ctx: RunCtx; facts: Facts; ts: TradingState | null; readAt: number | null; dbDown: boolean; online: boolean; pending: boolean }

const Ctx = createContext<Frame | null>(null);
const RUN_KEY = "kb.run";
const savedRun = () => { try { const n = Number(localStorage.getItem(RUN_KEY)); return Number.isFinite(n) && n > 0 ? n : null; } catch { return null; } };

/** Read the clock again every 15 s and when the app comes back, so a status ages even while no answer arrives. */
function useTick(ms: number) {
  const [, tick] = useState(0);
  useEffect(() => {
    const again = () => tick((n) => n + 1), id = setInterval(again, ms), sub = AppState.addEventListener("change", (s) => { if (s === "active") again(); });
    return () => { clearInterval(id); sub.remove(); };
  }, [ms]);
}

/** Why there is no run to show: still asking, the answer failed, or there is no run yet. */
export type Gate = { kind: "loading" } | { kind: "error"; error: unknown; retry: () => void } | { kind: "none" };
const GateCtx = createContext<Gate | null>(null);
/** Null while there is a run on screen (or outside the provider: signed out). */
export const useGate = () => useContext(GateCtx);

/** `path`: where the owner is, for how often the overview is asked (5 s on Home and Safety, 15 s elsewhere). `on`: only a
 *  signed-in owner's app asks at all. `snapshot`: the last visit's figures, for Home until the live answers land (web P7-2). The pages themselves are held back by app/_layout.tsx while `useGate()` says why. */
export function RunProvider({ children, path, on = true, snapshot = null }: { children: ReactNode; path: string; on?: boolean; snapshot?: Snapshot | null }) {
  const online = useOnline();
  const [picked, setPicked] = useState<number | null>(savedRun);
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, enabled: on, placeholderData: snapshot?.runs, ...poll(60_000) });
  const list = useMemo(() => runs.data ?? [], [runs.data]);
  const run: Run | undefined = list.find((r) => r.id === picked) ?? defaultRun(list);
  const paper = run?.kind === "paper";
  const overview = useQuery({ queryKey: ["overview", run?.id], queryFn: () => api.overview(run!.id), enabled: !!run, placeholderData: snapshot && run?.id === snapshot.runId ? snapshot.overview : undefined,
    refetchInterval: (q) => overviewPollMs(run, q.state.data, undefined, path), refetchIntervalInBackground: false });
  const book = useQuery({ queryKey: ["book", run?.id], queryFn: () => api.book(run!.id), enabled: paper, staleTime: STALE.daily, ...poll(300_000) });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: paper, retry: false, ...poll(60_000) });
  useTick(15_000);

  if (!on) return children;
  if (!run) {
    const gate: Gate = runs.isError ? { kind: "error", error: runs.error, retry: () => { void runs.refetch(); } } : { kind: runs.isPending ? "loading" : "none" };
    return <GateCtx.Provider value={gate}>{children}</GateCtx.Provider>;
  }
  // Stored figures: only Home gets them, with their time. The status, the halt bar and the meters are worked out from live
  // answers only, and every other page (Safety's Pause and Sell everything among them) waits: app/_layout.tsx.
  const stored = !!snapshot && (runs.isPlaceholderData || overview.isPlaceholderData);
  const o = stored ? undefined : overview.data, events = health.data?.events;
  const dbDown = !!o && overview.isError && dbUnreachable(overview.error);
  const link: PageLink = { offline: !online, dbDown, since: overview.dataUpdatedAt || null };
  const facts = shellFacts({ run, o, book: book.data, events, link, stored, failed: overview.isError });
  const ts = paper && (o || !online) ? tradingState(run, o, events, serverNow(), online, dbDown ? link.since ?? NaN : null) : null;
  const ctx: RunCtx = { run, runs: list, overview: stored ? overview.data : o, overviewError: !overview.data && overview.isError ? overview.error : undefined, retryOverview: () => { void overview.refetch(); },
    link, meters: stored ? undefined : { dayPct: facts.dayPct, dd: facts.limits?.dd ?? facts.dd, replay: run.kind === "replay", limits: facts.limits },
    pickRun: (id) => { setPicked(id); try { localStorage.setItem(RUN_KEY, String(id)); } catch { /* the pick lasts this visit */ } },
    risk: facts.risk, red: facts.red, stops: stored ? undefined : facts.stops,
    asOf: stored ? { at: snapshot.at, book: snapshot.runId === run.id ? snapshot.book : null, series: snapshot.runId === run.id ? snapshot.series : null } : null };
  return <GateCtx.Provider value={null}><Ctx.Provider value={{ ctx, facts, ts, readAt: stored ? snapshot.at : overview.dataUpdatedAt || null, dbDown, online, pending: overview.isPending }}>{children}</Ctx.Provider></GateCtx.Provider>;
}
export function useFrame(): Frame | null { return useContext(Ctx); }
export function useRunCtx(): RunCtx {
  const f = useContext(Ctx);
  if (!f) throw new Error("useRunCtx outside RunProvider");
  return f.ctx;
}
/** Tests: a page with a given context and no queries behind it. */
export const FrameCtx = Ctx;
