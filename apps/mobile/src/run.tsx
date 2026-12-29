// The run on screen and what every page needs to know about it: the phone app's side of the web's Shell. The answers and
// their timing are the web's (lib/poll.ts), and so is the maths (lib/shellstate.ts shellFacts), so a halt, a limit or a
// lost connection reads the same on both. Pages read it with useRunCtx(), the same fields as on the web.
import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { usePathname } from "expo-router";
import { AppState } from "react-native";
import { defaultRun, liveRun, runAsked } from "@kaibot/shared/derive";
import { dbUnreachable } from "@kaibot/shared/ownernotes";
import { overviewPollMs, poll, STALE } from "@kaibot/shared/poll";
import { figuresStand } from "@kaibot/shared/writes";
import { noteRead, useLiveRun } from "@kaibot/shared/commandstore";
import { serverNow } from "@kaibot/shared/serverclock";
import { type RunCtx, fromHealth, pageLink, shellFacts, toldBoth } from "@kaibot/shared/shellstate";
import type { Snapshot } from "@kaibot/shared/snapshot";
import { type TradingState, tradingState } from "@kaibot/shared/tradingstate";
import type { Run } from "@kaibot/shared/types";
import { useNewClose } from "@kaibot/shared/useNewClose";
import { useOnline } from "./net";
import { api } from "./webapi";

export type { RunCtx } from "@kaibot/shared/shellstate";
type Facts = ReturnType<typeof shellFacts>;
/** The frame's own facts beside RunCtx: the header, the status strip, the halt bar and the tab bar read these. */
export interface Frame { ctx: RunCtx; facts: Facts; ts: TradingState | null; readAt: number | null; dbDown: boolean; /** it failed with an error answer (W9-5) */ answered: boolean; online: boolean; /** nothing gets through: offline, or a dead spot that looks like a connection */ cut: boolean; pending: boolean; /** the list of runs is the server's, not the last visit's */ runsLive: boolean }

const Ctx = createContext<Frame | null>(null);
const RUN_KEY = "kb.run";
const savedRun = () => { try { const n = Number(localStorage.getItem(RUN_KEY)); return Number.isFinite(n) && n > 0 ? n : null; } catch { return null; } };

// R8-APP-2: the run that a tapped notification is about, until the list of runs has it. Not kept as this phone's own pick.
let asked = "";
const hear = new Set<() => void>(), listen = (f: () => void) => { hear.add(f); return () => { hear.delete(f); }; }, ask = (v: string) => { asked = v; hear.forEach((f) => f()); };
/** A notification's address as this app opens it: its run is shown, and the page's own address goes on. One of Activity that names no run is about the one in progress. */
export function pageOfRun(page: string): string {
  if (/[?&]run=\w/.test(page) || page === "/activity") ask(page === "/activity" ? "?run=live" : page);
  const to = page.replace(/([?&])run=\w*(&|$)/, (_m, a: string, b: string) => (b ? a : ""));
  return /^\/activity(\?|$)/.test(to) && !/[?&]symbol=/.test(to) ? `${to}${to.includes("?") ? "&" : "?"}symbol=` : to; // every stock: Activity may still be filtered from the last visit
}

/** Read the clock again every 15 s and when the app comes back, so a status ages even while no answer arrives. */
function useTick(ms: number) {
  const [n, tick] = useState(0);
  useEffect(() => {
    const again = () => tick((n) => n + 1), id = setInterval(again, ms), sub = AppState.addEventListener("change", (s) => { if (s === "active") again(); });
    return () => { clearInterval(id); sub.remove(); };
  }, [ms]);
  return n;
}

/** Why there is no run to show: still asking, the answer failed, or there is no run yet. */
export type Gate = { kind: "loading" } | { kind: "error"; error: unknown; retry: () => void } | { kind: "none" };
const GateCtx = createContext<Gate | null>(null);
/** Null while there is a run on screen (or outside the provider: signed out). */
export const useGate = () => useContext(GateCtx);

/** Where the owner is says how often the overview is asked (5 s on Home and Safety, 15 s elsewhere). `on`: only a
 *  signed-in owner's app asks at all. `snapshot`: the last visit's figures, for Home until the live answers land (web P7-2). What it hands down is the same object until
 *  something in it changes, so a new address or an answer with the same figures redraws no page. The pages are held back by app/_layout.tsx while `useGate()` says why. */
export function RunProvider({ children, on = true, snapshot = null }: { children: ReactNode; on?: boolean; snapshot?: Snapshot | null }) {
  const online = useOnline(), path = usePathname();
  const [picked, setPicked] = useState<number | null>(savedRun);
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, enabled: on, placeholderData: snapshot?.runs, ...poll(60_000) });
  const all = useMemo(() => runs.data ?? [], [runs.data]);
  const wanted = useSyncExternalStore(listen, () => asked), named = wanted && !runs.isPlaceholderData ? runAsked(wanted, all) : null, askAgain = runs.refetch;
  useEffect(() => {
    if (!named) { if (wanted && on) void askAgain(); return; } // a run newer than the list
    setPicked(named.id); // eslint-disable-line react-hooks/set-state-in-effect -- the run a notification names, once the list has it
    if (named.id === null) try { localStorage.removeItem(RUN_KEY); } catch { /* the pick lasts this visit */ }
    ask("");
  }, [wanted, named?.id, named?.said, on, askAgain]); // eslint-disable-line react-hooks/exhaustive-deps
  // W10-1: Safety is about the run in progress, the one its two controls act on, whatever run was picked for the other pages
  const viewed: Run | undefined = all.find((r) => r.id === picked) ?? defaultRun(all), shown = (path === "/safety" ? liveRun(all) : null) ?? viewed;
  const paper = shown?.kind === "paper";
  const overview = useQuery({ queryKey: ["overview", shown?.id], queryFn: () => noteRead(shown!.id, () => api.overview(shown!.id)), enabled: !!shown, placeholderData: snapshot && shown?.id === snapshot.runId ? snapshot.overview : undefined,
    refetchInterval: (q) => overviewPollMs(shown, q.state.data, undefined, path), refetchIntervalInBackground: false });
  const book = useQuery({ queryKey: ["book", shown?.id], queryFn: () => api.book(shown!.id), enabled: paper, staleTime: STALE.daily, ...poll(300_000) });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: paper, retry: false, ...poll(60_000) });
  const minute = useTick(15_000);

  // Stored figures: only Home gets them, with their time. The status, the halt bar and the meters are worked out from live
  // answers only, and every other page (Safety's Pause and Sell everything among them) waits: app/_layout.tsx.
  const stored = !!snapshot && (runs.isPlaceholderData || overview.isPlaceholderData);
  // while they stand in, a read without a connection is asked again and again; useNewClose asks once more for what failed all the same
  useEffect(() => { figuresStand(stored); return () => figuresStand(false); }, [stored]);
  // a dead spot: the phone says it is connected and nothing gets through
  const cut = !online || runs.failureCount > 1 || overview.failureCount > 1;
  const { data: healthRead, isError: healthFailed, error: healthError, dataUpdatedAt: healthAt } = health;
  const events = health.data?.events, healthData = health.data, { data: read, error, isError: failed, isPending: pending, dataUpdatedAt: readAt, refetch } = overview, booked = book.data;
  const data = useMemo(() => toldBoth(read, failed, readAt, healthData, healthAt), [read, failed, readAt, healthData, healthAt]);
  const [list, run] = useLiveRun(all, shown, stored ? undefined : data, readAt);
  useNewClose(shown, booked, stored ? undefined : data);
  const { isError: noRuns, error: runsError, isPending: asking, refetch: askRuns } = runs;
  const runsLive = runs.data !== undefined && !runs.isPlaceholderData;
  const filling = stored || overview.isLoading || book.isLoading || health.isLoading;
  const frame = useMemo<Frame | null>(() => {
    if (!run) return null;
    const o = stored ? undefined : data, dbDown = !!o && failed, answered = dbDown && !dbUnreachable(error);
    const link = pageLink({ online, failed, error, since: readAt, read: !!o, health: { data: healthRead, isError: healthFailed, error: healthError, dataUpdatedAt: healthAt } });
    const heard = !o && failed && healthRead ? fromHealth(healthRead, run) : undefined;
    const facts = shellFacts({ run, o, heard, book: booked, events, link, stored, failed });
    const ts = run.kind === "paper" && (facts.known || !online) ? tradingState(run, facts.known, events, serverNow(), online, link.dbDown && !link.off ? link.since ?? NaN : null, link.answered) : null;
    const ctx: RunCtx = { run, viewed: viewed?.id === run.id ? null : viewed, runsUnread: noRuns, runs: list, overview: data, overviewError: !data && failed ? error : undefined, retryOverview: () => { void refetch(); },
      link, meters: stored ? undefined : { dayPct: facts.dayPct, dd: facts.limits?.dd ?? facts.dd, replay: run.kind === "replay", limits: facts.limits },
      pickRun: (id) => { if (id === viewed?.id) return; setPicked(id); try { localStorage.setItem(RUN_KEY, String(id)); } catch { /* the pick lasts this visit */ } },
      risk: facts.risk, red: facts.red, close: facts.close, stops: stored ? undefined : facts.stops, filling,
      asOf: stored && snapshot ? { at: snapshot.at, book: snapshot.runId === run.id ? snapshot.book : null, series: snapshot.runId === run.id ? snapshot.series : null } : null };
    return { ctx, facts, ts, readAt: stored && snapshot ? snapshot.at : readAt || null, dbDown, answered, online, cut, pending, runsLive };
    // `minute`: the clock is part of the status, so it is read again every 15 s
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run, viewed, noRuns, list, data, error, failed, pending, readAt, refetch, booked, events, healthRead, healthFailed, healthError, healthAt, online, cut, stored, snapshot, minute, runsLive, filling]);
  const gate = useMemo<Gate | null>(() => (run ? null : noRuns ? { kind: "error", error: runsError, retry: () => { void askRuns(); } } : { kind: asking ? "loading" : "none" }), [run, noRuns, runsError, asking, askRuns]);

  if (!on) return children;
  return <GateCtx.Provider value={gate}><Ctx.Provider value={frame}>{children}</Ctx.Provider></GateCtx.Provider>;
}
export function useFrame(): Frame | null { return useContext(Ctx); }
export function useRunCtx(): RunCtx {
  const f = useContext(Ctx);
  if (!f) throw new Error("useRunCtx outside RunProvider");
  return f.ctx;
}
/** Tests: a page with a given context and no queries behind it. */
export const FrameCtx = Ctx;
