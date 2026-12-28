// Activity's answers (kb_tape paged, kb_health, the plan, the book and the closed holdings) as rows: the state behind
// pages/Activity.tsx and the phone app's ActivityScreen. No DOM. What is shown is lib/activityview.ts.
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { FILTERS, type Filter, type Item, PAGE, type Row, type Signal, itemTs, kindOf, rowHas, shownRows } from "./activityview";
import { type Overview, type Run, api } from "./api";
import { heldBook } from "./book";
import { carriesFrom } from "./carry";
import { caEvents } from "./corpactions";
import { unfilledFrom } from "./engineevents";
import { closeAt } from "./extended";
import { experimentTag, experimentsFrom, findExperiment } from "./experiment";
import { ruleName } from "./explain";
import { parsePlan, parseSold, withExpired } from "./multiday";
import { nextAction } from "./nextaction";
import { daySummary, groupOrders, sessionOf, sharesLeft, summaryText } from "./orders";
import { carriedToday, carryNow, lastPlan, sessionDate } from "./plantoday";
import { planRun, withStop } from "./planwords";
import { STALE, poll, stackPoll } from "./poll";
import { dedupeTape, nextTapeBefore } from "./results";
import { type Fill, eventsFrom, healthSales, mergeSales } from "./tapesales";

export function useActivity(o: { run: Run; overview: Overview | undefined; filter: Filter; symbol: string | null; testOnly: boolean;
  /** the shell's engineChip, for "when do the first orders go out" */ engine: (events: Awaited<ReturnType<typeof api.health>>["events"] | undefined) => unknown }) {
  const { run, overview, filter, symbol, testOnly } = o;
  const q = useInfiniteQuery({
    queryKey: ["tape", run.id],
    queryFn: ({ pageParam }) => api.tape(run.id, PAGE, pageParam),
    initialPageParam: undefined as string | undefined,
    // W6-9 (#1598): the next page overlaps the last row's instant, so rows sharing it are not skipped (lib/results)
    getNextPageParam: (last, _all, lastParam) => (last.length === PAGE ? nextTapeBefore(last[last.length - 1].ts, lastParam) : undefined),
    ...stackPoll(run.kind === "paper" ? 15_000 : false),
  });
  // P7-12 (#1678): with older pages shown, only the newest page is asked again (not every loaded page)
  const stacked = (q.data?.pages.length ?? 0) > 1;
  const head = useQuery({ queryKey: ["tape-head", run.id], queryFn: () => api.tape(run.id, PAGE), enabled: stacked,
    ...poll(run.kind === "paper" ? 15_000 : false) });
  // #266: buys the multi-day rule left out because of an announced corporate action (engine events, read through
  // kb_health; none until the engine and the RPC send them). The same query as Engine's, so it is shared.
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: run.kind === "paper", retry: false, ...poll(60_000) });
  const loaded = dedupeTape([...(stacked ? head.data ?? [] : []), ...(q.data?.pages.flat() ?? [])]);
  // #884 (W-7): the tape's own events (0056) with kb_health's, once each; none of them is a tape row of its own
  const events = eventsFrom(loaded, health.data?.events);
  const caRows: Row[] = caEvents(events.filter((e) => e.run_id === null || e.run_id === run.id))
    .map((c) => ({ kind: "ca", c, ts: c.ts }));
  // #333: an order of the multi-day rule the venue let expire at the close with shares left (kb_health's events)
  // R51-PHONE-1: booked after its day (the engine was away at the close, or everything was being sold), it stands at the close it expired at
  const gone = unfilledFrom(events, run.id), unfRows: Row[] = gone.map((u) => ({ kind: "unf", u, ts: u.session && u.session < sessionOf(u.ts) ? new Date(closeAt(u.session)).toISOString() : u.ts }));
  // Product, 24 Nov 2026: a plan whose fill session is over is not shown as planned buys anywhere; here it is one quiet
  // line, how it ended (lib/plantoday.ts). Same queries as Positions', so they are shared.
  const paper = run.kind === "paper";
  const planQ = useQuery({ queryKey: ["md-plan", run.id], queryFn: () => api.multidayPlan(run.id), enabled: paper, retry: false, ...poll(60_000) });
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: paper, staleTime: STALE.daily, ...poll(paper ? 300_000 : false) });
  const plans = withStop(withExpired(parsePlan(planQ.data), gone), planRun(run, overview), overview?.pending_commands), today = sessionDate(), held = heldBook(book.data, overview?.ledger);
  const last = paper ? lastPlan(plans, unfilledFrom(health.data?.events, run.id), book.data, today,
    carriedToday(plans, carriesFrom(health.data?.events, run.id), today, carryNow(run, overview, held))) : null;
  // #884: sales the watchdog made, from kb_health while the tape does not list them (before 0056)
  const all: Item[] = [...loaded.filter((it): it is Item => it.kind !== "event"),
    ...mergeSales(loaded, healthSales(health.data?.events, run.id), !q.hasNextPage)];
  const halts: Row[] = (overview?.halts_today ?? []).map((h) => ({ kind: "halt", h, ts: h.ts }));
  // #1325: fills become orders; a multi-day sale's result comes from the closed holding (the same query as Positions')
  const soldQ = useQuery({ queryKey: ["md-sold", run.id, 50], queryFn: () => api.bookClosed(run.id, 50), enabled: paper, retry: false, ...poll(300_000) });
  const orders = groupOrders(all.filter((it): it is Fill => it.kind === "fill"), parseSold(soldQ.data));
  const orderRows: Row[] = orders.map((o) => ({ kind: "order", o: { ...o, left: sharesLeft(o, held) }, ts: o.ts }));
  const signalRows: Row[] = all.filter((it): it is Signal => it.kind === "signal" && (testOnly || it.mode !== "shadow"))
    .map((it) => ({ kind: "item", it, ts: itemTs(it) }));
  const planRows: Row[] = plans.filter((p) => p.decidedAt && (p.decides !== false || p.orders.length || p.sellSoon.length)).map((p) => ({ kind: "plan", p, ts: p.decidedAt! }));
  const everyRow = [...halts, ...caRows, ...unfRows, ...orderRows, ...signalRows, ...planRows].sort((a, b) => b.ts.localeCompare(a.ts));
  const rows = everyRow.filter((r) => (filter === "all" || kindOf(r) === filter) && (!symbol || rowHas(r, symbol)));
  const shownFilters = FILTERS.filter(([k]) => k === "all" || k === filter || everyRow.some((r) => kindOf(r) === k));
  // #1325: a send day under one header with its summary
  const daySummaries = new Map<string, string>();
  for (const d of new Set(orders.map((o) => o.session))) {
    const os = orders.filter((o) => o.session === d);
    const nf = gone.filter((u) => (u.session ?? sessionOf(u.ts)) === d), part = nf.filter((u) => u.filled > 0).length;
    daySummaries.set(d, summaryText(daySummary(os, plans, nf.length - part, part)));
  }
  const exps = experimentsFrom(overview?.heartbeat.find((h) => h.process === "engine")?.detail ?? null);
  // S7-13 (#1679): an empty Activity says when the first orders go out (lib/nextaction.ts)
  const emptyNext = paper && overview && !all.length ? nextAction({ run, detail: overview.heartbeat.find((h) => h.process === "engine")?.detail,
    engine: o.engine(health.data?.events) as never, held: book.data?.positions.length ?? 0, pending: overview.pending_commands, events: (health.data?.events ?? []).filter((e) => e.run_id === null || e.run_id === run.id) }) : null;
  const expShown = exps.find((e) => e.experiment && rows.some((r) => (r.kind === "item" && findExperiment(r.it.strategy, [e]))
    || (r.kind === "order" && findExperiment(r.o.strategy, [e])))) ?? null;
  return { q, health, rows,
    /** what is shown was read before, and the last read failed: the list itself, or its newest page while older ones are shown */
    stale: !!q.data && (q.isError || (stacked && head.isError)), reread: () => { if (q.isError) void q.refetch(); if (stacked && head.isError) void head.refetch(); }, shown: shownRows(rows, daySummaries, symbol), any: all.length > 0, filters: shownFilters, exps, emptyNext,
    lastPlan: last?.text ?? null, loading: q.isPending || (paper && health.isPending),
    /** the list's name says the experiment once, never a tag on every row (#1325) */
    label: expShown ? `Activity · ${ruleName(expShown.strategy)}: ${experimentTag(expShown)}` : "Activity",
    /** signals of rules that are only measured */ testOnlyN: all.filter((it) => it.kind === "signal" && it.mode === "shadow").length };
}
