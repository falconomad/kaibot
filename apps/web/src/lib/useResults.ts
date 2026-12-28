// Results' answers and figures (kb_equity_series, kb_results_orders, kb_book, kb_book_closed): the state behind
// pages/Results.tsx and the phone app's ResultsScreen. No DOM. The maths is lib/results.ts.
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { type Overview, type Run, api, optionalRpc } from "./api";
import type { SeriesPoint } from "./book";
import { runEnd } from "./endline";
import { tone } from "./fmt";
import { etInstant } from "./nextaction";
import { closeMin, hm, tradingDayFrom } from "./nyse";
import { spyGapText } from "./marks";
import { curve } from "./model";
import { type Sold, parseSold } from "./multiday";
import { STALE } from "./poll";
import { ownLimits } from "./rule";
import { useRunProfile } from "../profiles/runs";
import { type Contribution, type Order, type Period, type PeriodKey, type Week, arrowMoney, arrowPct, comparison, contributions, defaultPeriod, dm, figures, helpedHurt, ordersOf, periods,
  points, runOrders, spyGapIn, wdm, weeks } from "./results";

export const pct1 = (v: number) => `${Number(Math.abs(v).toFixed(1))}%`;
/** The colour of a figure as printed: a per cent that reads 0.0% is flat, never a red or green zero. */
export const toneOf = (v: number | null | undefined, dp = 2) => tone(v === null || v === undefined ? 0 : Number(v.toFixed(dp)));
export const tp = (v: number | null | undefined) => toneOf(v, 1);
// A figure in a gain or loss colour gets its ▲ / ▼ from the stylesheet (app.css `.num.gain::before`): sign only here, so the
// arrow is never doubled. Plain text (the week sentences, the second lines) carries the arrow itself.
export const sp = (v: number | null | undefined) => arrowPct(v).replace(/^[▲▼] /, "");
export const sm = (v: number | null | undefined) => arrowMoney(v).replace(/^[▲▼] /, "");

const LIVE = ["scheduled", "running", "paused"];
/** Nothing is added to this run any more: it ended, or it is a replay. */
export const runOver = (run: Pick<Run, "kind" | "status">) => run.kind !== "paper" || !LIVE.includes(run.status);

/** W10-5: the first close is the start day's own: 13:00 ET on a short day. */
export function firstResults(runStart: string | null): string {
  if (!runStart) return "The first results appear after the first close.";
  const d = tradingDayFrom(runStart), berlin = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  return `The first results appear after the first close, ${wdm(d)} at ${berlin.format(etInstant(d, closeMin(d)))} Berlin (${hm(closeMin(d))} ET).`;
}

export function useResults(run: Run, overview: Overview | undefined, pick: PeriodKey | null) {
  const paper = run.kind === "paper";
  const series = useQuery({ queryKey: ["equity_series", run.id], queryFn: () => api.equitySeries(run.id), staleTime: STALE.daily, retry: false });
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: paper, staleTime: STALE.daily });
  const soldQ = useQuery({ queryKey: ["md-sold", run.id, 200], queryFn: () => api.bookClosed(run.id, 200), enabled: paper, staleTime: STALE.daily, retry: false });
  const ended = paper && !LIVE.includes(run.status), rp = useRunProfile(run.id, ended);
  const daily = overview?.daily ?? [];
  const runStart = run.started_on ?? daily[0]?.session ?? null;
  const orderQ = useQuery({ queryKey: ["results-orders", run.id, runStart], enabled: !!runStart, staleTime: STALE.daily,
    queryFn: () => runOrders(() => optionalRpc("kb_results_orders", { p_run_id: run.id }), (before) => api.tape(run.id, 500, before), runStart!) });
  const base = { series, book, orderQ, runStart, paper };
  // S7-1 (#1642): a failed pot by day is an error with Try again, also when the overview has sessions.
  if (series.isError) return { ...base, state: "error" as const };
  if (series.isPending || !overview || rp.isLoading) return { ...base, state: "loading" as const };
  // A replay (or a run before the ledger) has no marked closes: its line is the realised results by day, as on Home.
  const marked: SeriesPoint[] = (series.data ?? []).filter((p) => p.marked).length ? series.data!
    : curve(run.amount_usd, daily).map((c) => ({ session: c.session, closeEquity: c.pot, marked: false }));
  const all = points(run.amount_usd, marked, daily);
  const over = runOver(run);
  // R58-WEB-2: an ended Custom run's own line; none when its rule can't be read or was saved again since it started (R59-WEB-1)
  const e = runEnd(overview, run), p = ended && e?.source !== "book" && rp.data !== null ? rp.data?.profile : null, saved = p?.kind === "custom" ? ownLimits(p.current.settings).endPct : undefined;
  const line = p === undefined || (p?.kind === "custom" && p.pending) ? null : saved ?? e?.pct ?? null, off = line !== null && line >= 100; // S7-10 (#1650): lib/endline, the same as Home and Rule

  if (!all.length) return { ...base, state: "empty" as const,
    text: firstResults(runStart) };
  const ps = periods(all, runStart, undefined, over);
  const def = defaultPeriod(all, runStart);
  const key: PeriodKey = pick && ps.find((p) => p.key === pick)?.enabled ? pick : def;
  const period = ps.find((p) => p.key === key)!;
  const fig = figures(period.pts, period.prev, run.amount_usd)!;
  const sold = parseSold(soldQ.data);
  const orders = orderQ.data ? ordersOf(orderQ.data.rows, sold) : null;
  const ws = weeks(all, run.amount_usd, orders, orderQ.isError || !runStart, orderQ.data?.complete === false ? orders?.[0]?.session : "", over);
  const shownWeeks = ws.filter((w) => w.fig.to >= period.pts[0].session);
  const cmp = comparison(fig.potUsd, fig.sameUsd);
  // W6-6 (#1580): sessions of the period with no SPY return count as unchanged; say so beside the comparison
  const gap = spyGapIn(period.pts, period.prev);
  const gapText = spyGapText(gap);
  const ordered = new Map<string, { sold: number; bought: number }>();
  for (const o of orders ?? []) {
    const d = ordered.get(o.session) ?? { sold: 0, bought: 0 };
    if (o.side === "sell") d.sold++; else d.bought++;
    ordered.set(o.session, d);
  }

  const nOrders = orders === null ? null : orders.filter((o) => o.session >= period.pts[0].session && o.session <= period.pts[period.pts.length - 1].session)
    .reduce((a, o) => (o.side === "sell" ? { ...a, sold: a.sold + 1 } : { ...a, bought: a.bought + 1 }), { sold: 0, bought: 0 });

  const label: Record<PeriodKey, string> = { week: ps.find((p) => p.key === "week")?.name ?? "This week", month: "Month", run: `Since ${dm(runStart ?? all[0].session)}` };
  return { ...base, state: "ready" as const, all, ps, key, period, fig, orders, soldLoading: soldQ.isLoading, /** null: not read, or the list may be cut */ sold: Array.isArray(soldQ.data) && sold.length < 200 ? sold : null, shownWeeks, /** for the chart */ line: off ? null : line, nOrders, label,
    /** "$24 ahead of the same amount in SPY." and SPY fully invested beside it */
    cmp, spyFull: `SPY fully invested: ${sp(fig.spyPct)}${gap ? ` · ${gap === 1 ? "1 day" : `${gap} days`} not known` : ""}.`,
    gapNote: gapText ? `${gapText}: the SPY figures above and the line in the chart are off by that day's move.` : null,
    ended: !ended ? null : `This run ended on ${run.ended_on ? wdm(run.ended_on) : wdm(all[all.length - 1].session)}${line !== null && fig.maxBelow >= line - 0.05 ? `: the pot fell ${pct1(line)} below its peak.` : "."}`,
    /** the three facts under the chart */
    facts: [{ label: "Below peak", value: fig.maxBelow < 0.05 ? "At its peak" : `${pct1(fig.maxBelow)} at most` }, { label: over || off ? "End line" : "Run ends at", value: line === null ? "Not known yet" : off ? "Off" : pct1(line) },
      { label: "Orders", wait: nOrders === null && !orderQ.isError, value: nOrders === null ? (orderQ.isError ? "Not loaded" : "Loading…") : nOrders.bought + nOrders.sold ? `${nOrders.bought} in, ${nOrders.sold} out` : "None" }],
    same: fig.samePct === null ? "Same amount in SPY: not known for this run." : `Same amount in SPY: ${arrowPct(fig.samePct)}${fig.sameUsd === null ? "" : ` (${arrowMoney(fig.sameUsd)})`}.`,
    chart: { data: period.pts.map((p) => ({ session: p.session, pot: p.pot, spy: p.spy, ...(p.same !== null ? { spyMatched: p.same } : {}), ...(p.spyMissing ? { spyMissing: true } : {}) })),
      start: period.prev?.pot ?? run.amount_usd,
      base: period.prev ? { pot: period.prev.pot, spy: period.prev.spy, ...(period.prev.same !== null ? { same: period.prev.same } : {}) } : { pot: run.amount_usd, spy: run.amount_usd, same: run.amount_usd },
      peaks: period.pts.map((p) => p.belowPct), orderDays: orders === null ? null : [...ordered].map(([session, n]) => ({ session, ...n })) } };
}
export type ResultsReady = Extract<ReturnType<typeof useResults>, { state: "ready" }>;

export const RESULT_WORDS = {
  short: "Month and since the start: after the first week.", replay: "Replay: these numbers come from past data, not paper trading.",
  oneClose: "The chart starts after the second close.", partial: "Only the newest orders are counted: the run has more than this page reads at once.",
  helped: "Since bought, or until sold, in this period.", noHold: "Nothing bought or held in this period.",
} as const;
/** A week's name in the list: its days, and "so far" or its sessions when it is not a whole week. */
export const weekName = (w: Week, name: string) => `${name}${w.soFar ? " · so far" : w.fig.sessions < 5 ? ` · ${w.fig.sessions} session${w.fig.sessions === 1 ? "" : "s"}` : ""}`;

/** What helped, what hurt: what each stock added in the period (lib/results.contributions). For a week or a month the
 *  book at the close before it is read too (kb_book with p_session). A check before anything is shown: the stocks must
 *  add up to the pot's change, give or take cash and costs; when they do not, no stock figure is shown rather than a wrong one. */
export function useHelpedHurt(...of: Parameters<typeof helpedHurtOf>) {
  const h = helpedHurtOf(...of), [late, setLate] = useState(false);
  useEffect(() => { const t = setTimeout(() => setLate(true), 4_000); return () => clearTimeout(t); }, []);
  return { ...h, /** what stands under it may be drawn: this part has its height, or takes too long */ shown: late || h.state !== "loading" };
}
function helpedHurtOf(runId: number, r: { period: Period; orders: Order[] | null; book: ReturnType<typeof useResults>["book"]; orderQ: ReturnType<typeof useResults>["orderQ"]; fig: { potUsd: number }; sold: Sold[] | null; soldLoading: boolean }) {
  const { period, orders, sold, book: endBook, orderQ, fig: { potUsd } } = r;
  const at = period.prev?.session ?? null;
  const start = useQuery({ queryKey: ["book", runId, at], queryFn: () => api.bookAt(runId, at!), enabled: !!at, staleTime: STALE.immutable });
  const failed = endBook.isError ? endBook : start.isError ? start : !orders && orderQ.isError ? orderQ : null;
  if (failed) return { state: "error" as const, failed };
  if (!endBook.data || !orders || r.soldLoading || (at && !start.data)) return { state: "loading" as const };
  const from = period.pts[0].session, cs: Contribution[] = contributions(at ? start.data! : null, endBook.data, orders.filter((o) => o.session >= from), (sold ?? []).filter((x) => x.closed >= from));
  const sum = cs.reduce((a, c) => a + c.usd, 0), potEnd = period.pts[period.pts.length - 1].pot;
  if (Math.abs(sum - potUsd) > Math.max(100, 0.005 * potEnd)) return { state: "off" as const,
    text: `The stock figures for this period do not add up to the pot's change yet (${arrowMoney(sum)} against ${arrowMoney(potUsd)}), so they are not shown yet.` };
  if (!cs.length) return { state: "none" as const };
  return { state: "ready" as const, hh: helpedHurt(cs),
    rest: Math.abs(sum - potUsd) >= 1 ? `The stocks${sold ? ", with their dividends," : ""} add up to ${arrowMoney(sum)}; the pot changed ${arrowMoney(potUsd)}. The rest is ${sold ? "cash and costs" : "cash, costs and the dividends of stocks sold"}.` : null };
}

/** Each week's two bars, kaibo and SPY, as shares of the largest move in the list: one scale for all of them. */
export function weekBars(ws: Week[]): Map<string, { pot: number; spy: number }> {
  const top = Math.max(0.1, ...ws.flatMap((w) => [Math.abs(w.fig.potPct), Math.abs(w.fig.spyPct ?? 0)]));
  return new Map(ws.map((w) => [w.monday, { pot: Math.abs(w.fig.potPct) / top, spy: Math.abs(w.fig.spyPct ?? 0) / top }]));
}
