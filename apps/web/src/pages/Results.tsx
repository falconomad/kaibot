// #1321 (UI-03, audit 5): Results replaces Report (docs/design/results_page.md). The week is the unit, because the rule
// decides once a week: a day is only ever a row inside a week (the week sheet's "Day by day").
// Data: lib/results.ts (pure). Until kb_results (#1349) is applied, the weeks and the stocks come from kb_equity_series,
// kb_results_orders (0100; kb_tape, paged, while it is missing), kb_book_closed and kb_book; nothing is invented when one
// of them is missing.
import type { ReactNode } from "react";
import type { Tone } from "../components/Tone";
import "../components/tones.css";
import { RunBadges } from "../profiles/RunBadges";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import "./results.css";
import { spyGapText } from "../lib/marks";
import { useRunCtx } from "../components/Shell";
import { ErrorState } from "../components/States";
import { Sheet } from "../components/Sheet";
import { PotChart } from "../components/PotChart";
import { DownloadBlock } from "../components/Download";
import { api, optionalRpc } from "../lib/api";
import type { SeriesPoint } from "../lib/book";
import { curve } from "../lib/model";
import { runEnd } from "../lib/endline";
import { STALE } from "../lib/poll";
import { parseSold, reasonText } from "../lib/multiday";
import { px, tone } from "../lib/fmt";
import { SAME_NOTE, arrowMoney, arrowPct, comparison, contributions, defaultPeriod, dm, figures, helpedHurt, ordersOf, periods,
  points, span, runOrders, spyGapIn, wdm, weeks, type Contribution, type Order, type Period, type PeriodKey, type Week } from "../lib/results";

const pct1 = (v: number) => `${Number(Math.abs(v).toFixed(1))}%`;
/** The colour of a figure as printed: a per cent that reads 0.0% is flat, never a red or green zero. */
const toneOf = (v: number | null | undefined, dp = 2) => tone(v === null || v === undefined ? 0 : Number(v.toFixed(dp)));
/** The card's tone from the figure as it is shown: a week that rounds to 0.0% is grey, never red. */
const shownTone = (v: number | null | undefined): Tone => { const t = toneOf(v, 1); return t === "gain" ? "green" : t === "loss" ? "red" : "grey"; };
const tp = (v: number | null | undefined) => toneOf(v, 1);
const LIVE = ["scheduled", "running", "paused"];
// A figure in a gain or loss colour gets its ▲ / ▼ from the stylesheet (app.css `.num.gain::before`): sign only here, so the
// arrow is never doubled. Plain text (the week sentences, the second lines) carries the arrow itself.
const sp = (v: number | null | undefined) => arrowPct(v).replace(/^[▲▼] /, "");
const sm = (v: number | null | undefined) => arrowMoney(v).replace(/^[▲▼] /, "");

export function Results() {
  const { run, overview } = useRunCtx();
  const paper = run.kind === "paper";
  const series = useQuery({ queryKey: ["equity_series", run.id], queryFn: () => api.equitySeries(run.id), staleTime: STALE.daily, retry: false });
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: paper, staleTime: STALE.daily });
  const soldQ = useQuery({ queryKey: ["md-sold", run.id, 200], queryFn: () => api.bookClosed(run.id, 200), enabled: paper, staleTime: STALE.daily, retry: false });
  const daily = overview?.daily ?? [];
  const runStart = run.started_on ?? daily[0]?.session ?? null;
  const orderQ = useQuery({ queryKey: ["results-orders", run.id, runStart], enabled: !!runStart, staleTime: STALE.daily,
    queryFn: () => runOrders(() => optionalRpc("kb_results_orders", { p_run_id: run.id }), (before) => api.tape(run.id, 500, before), runStart!) });
  // N7-12 (#1675): the period is in the address (?period=month), replaced so it adds no history entry; a reload or a
  // shared link keeps it
  const [params, setParams] = useSearchParams();
  const asked = params.get("period");
  const pick: PeriodKey | null = asked === "week" || asked === "month" || asked === "run" ? asked : null;
  const setPick = (k: PeriodKey) => setParams((p) => { const q = new URLSearchParams(p); q.set("period", k); return q; }, { replace: true, preventScrollReset: true });
  const [week, setWeek] = useState<Week | null>(null);
  const [dl, setDl] = useState(false);

  const title = <><h1 className="page-title">Results</h1><RunBadges run={run} /></>;
  // S7-1 (#1642): a failed pot by day is an error with Try again, also when the overview has sessions. Never back to the
  // skeleton by itself: only Try again asks once more.
  if (series.isError) return <>{title}<ErrorState what="The pot by day" error={series.error} retry={() => void series.refetch()} /></>;
  if (series.isPending || !overview) return <>{title}<ResultsSkeleton /></>;

  // A replay (or a run before the ledger) has no marked closes: its line is the realised results by day, as on Home.
  const marked: SeriesPoint[] = (series.data ?? []).filter((p) => p.marked).length ? series.data!
    : curve(run.amount_usd, daily).map((c) => ({ session: c.session, closeEquity: c.pot, marked: false }));
  const all = points(run.amount_usd, marked, daily);
  const ended = paper && !LIVE.includes(run.status);
  const line = runEnd(overview, run)?.pct ?? null; // S7-10 (#1650): lib/endline, the same as Home and Rule

  if (!all.length) return (
    <>
      {title}
      <section className="card res-first" aria-label="Results">
        <p>The first results appear after the first close{runStart ? `, ${wdm(runStart)}` : ""} at 22:00 Berlin (16:00 ET).</p>
      </section>
    </>
  );

  const ps = periods(all, runStart);
  const def = defaultPeriod(all, runStart);
  const key = pick && ps.find((p) => p.key === pick)?.enabled ? pick : def;
  const period = ps.find((p) => p.key === key)!;
  const fig = figures(period.pts, period.prev, run.amount_usd)!;
  const sold = parseSold(soldQ.data);
  const orders = orderQ.data ? ordersOf(orderQ.data.rows, sold) : null;
  const ws = weeks(all, run.amount_usd, orders ?? []);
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

  return (
    <>
      {title}
      {ended && <p className="res-ended" role="status">This run ended on {run.ended_on ? wdm(run.ended_on) : wdm(all[all.length - 1].session)}
        {line !== null && fig.maxBelow >= line - 0.05 ? `: the pot fell ${pct1(line)} below its peak.` : "."}</p>}
      {run.kind === "replay" && <p className="muted res-note">Replay: these numbers come from past data, not paper trading.</p>}

      <PeriodSwitch ps={ps} value={key} runStart={runStart ?? all[0].session} onPick={setPick} />
      <p className="res-period">{period.label}</p>
      {!ps[1].enabled && <p className="muted res-note">Month and since the start: after the first week.</p>}

      <section className="card res-figs" aria-label="Figures">
        <Tile tone={shownTone(fig.potPct)} label="Pot" value={sp(fig.potPct)} sub={arrowMoney(fig.potUsd)} t={tp(fig.potPct)} />
        <Tile tone="spy" label="Same amount in SPY" value={fig.samePct === null ? "—" : sp(fig.samePct)} sub={fig.sameUsd === null ? "not known for this run" : arrowMoney(fig.sameUsd)}
          t={tp(fig.samePct)} info={SAME_NOTE} />
        <Tile tone="blue" label="Below peak" value={fig.maxBelow < 0.05 ? "At its peak" : `${pct1(fig.maxBelow)} at most`}
          sub={line === null ? "end line not known yet" : `ends at ${pct1(line)}`} t="flat" bar={line ? fig.maxBelow / line : null} />
        {/* colour v6 (approved prototype): the period's orders; SPY fully invested keeps its figure in the line below and in the chart */}
        <Tile tone="violet" label="Orders" value={nOrders === null ? "—" : String(nOrders.sold + nOrders.bought)} t="flat"
          sub={nOrders === null ? (orderQ.isError ? "not loaded" : "loading") : <><span className="res-b">{nOrders.bought} bought</span> · <span className="res-s">{nOrders.sold} sold</span></>} />
      </section>
      <p className="res-cmp" title={SAME_NOTE}>{cmp} <span className="muted num">SPY fully invested: {sp(fig.spyPct)}{gap ? ` · ${gap === 1 ? "1 day" : `${gap} days`} not known` : ""}.</span></p>
      {gapText && <p className="muted res-note" role="note">{gapText}: the SPY figures above and the line in the chart are off by that day's move.</p>}

      <section className="card res-chart" aria-label="Pot over the period">
        {period.pts.length < 2 ? <p className="muted">The chart starts after the second close.</p> : (
          <PotChart data={period.pts.map((p) => ({ session: p.session, pot: p.pot, spy: p.spy, ...(p.same !== null ? { spyMatched: p.same } : {}), ...(p.spyMissing ? { spyMissing: true } : {}) }))}
            start={period.prev?.pot ?? run.amount_usd} benchmark="same"
            base={period.prev ? { pot: period.prev.pot, spy: period.prev.spy, ...(period.prev.same !== null ? { same: period.prev.same } : {}) }
              : { pot: run.amount_usd, spy: run.amount_usd, same: run.amount_usd }}
            views peaks={period.pts.map((p) => p.belowPct)} endLine={line}
            orderDays={[...ordered].map(([session, n]) => ({ session, ...n }))} />
        )}
      </section>

      <section className="res-weeks" aria-labelledby="wk-h">
        <h2 id="wk-h">Week by week</h2>
        {orderQ.isError && <ErrorState compact what="The orders of each week" error={orderQ.error} retry={() => orderQ.refetch()} />}
        {orderQ.data && !orderQ.data.complete && <p className="muted res-note">Only the newest orders are counted: the run has more than this page reads at once.</p>}
        <WeekTable rows={shownWeeks} loading={orderQ.isPending && !!runStart} onOpen={setWeek} />
      </section>

      {paper && <HelpedHurt runId={run.id} period={period} orders={orders} endBook={book} potUsd={fig.potUsd} />}

      {/* S7-23 (#1679): "Against the test" is on Rule › Evidence (it was shown on both pages); the month's statement and the
          CSV files (#1290) are one row here, opening a sheet, so the page ends after what helped and what hurt */}
      <nav className="card more-list res-more tfill t-cyan" aria-label="More results">
        <button type="button" className="more-row" aria-haspopup="dialog" onClick={() => setDl(true)}>
          <span><b>Statement and downloads</b><span className="muted">The month's statement, fills and the pot by day as CSV files</span></span>
          <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
        </button>
      </nav>
      <Sheet open={dl} onClose={() => setDl(false)} title="Statement and downloads">
        {dl && <DownloadBlock run={run} series={series.data} />}
      </Sheet>


      <Sheet open={!!week} onClose={() => setWeek(null)} title={week ? span(week.fig.from, week.fig.to) : ""}>
        {week && <WeekDetail w={week} />}
      </Sheet>
    </>
  );
}

function ResultsSkeleton() {
  return (
    <div role="status" aria-busy="true" aria-label="Loading results" className="res-sk">
      <span className="sk" style={{ height: 52, borderRadius: "var(--r-pill)" }} />
      <span className="sk" style={{ height: 150 }} />
      <span className="sk" style={{ height: 220 }} />
      <span className="sk" style={{ height: 64 }} /><span className="sk" style={{ height: 64 }} /><span className="sk" style={{ height: 64 }} />
    </div>
  );
}

/** The period switch: a radio group (results_page.md section 7), arrows move and select. */
function PeriodSwitch({ ps, value, runStart, onPick }: { ps: Period[]; value: PeriodKey; runStart: string; onPick: (k: PeriodKey) => void }) {
  const on = ps.filter((p) => p.enabled);
  const label: Record<PeriodKey, string> = { week: ps.find((p) => p.key === "week")?.name ?? "This week", month: "Month", run: `Since ${dm(runStart)}` };
  const key = (e: React.KeyboardEvent) => {
    const d = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const i = on.findIndex((p) => p.key === value);
    const next = on[(i + d + on.length) % on.length];
    onPick(next.key);
    (e.currentTarget.querySelector(`[data-k="${next.key}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <div className="seg res-seg" role="radiogroup" aria-label="Period" onKeyDown={key}>
      {ps.map((p) => (
        <button key={p.key} type="button" role="radio" data-k={p.key} aria-checked={p.key === value} tabIndex={p.key === value ? 0 : -1}
          disabled={!p.enabled} onClick={() => onPick(p.key)}>{label[p.key]}</button>
      ))}
    </div>
  );
}

function Tile({ label, value, sub, t, info, tone, bar = null }: { label: string; value: string; sub: ReactNode; t: string; info?: string; tone: Tone;
  /** how much of the way to the end line (0-1) */ bar?: number | null }) {
  return (
    <div className={`res-tile t-${tone}`}>
      <span className="res-tile-l" title={info}>{label}</span>
      <b className={`res-tile-v num ${t}`}>{value}</b>
      <span className="res-tile-s num muted">{sub}</span>
      {bar !== null && <span className="res-tile-bar" aria-hidden="true"><i style={{ transform: `scaleX(${Math.min(1, Math.max(0, bar))})` }} /></span>}
    </div>
  );
}

function WeekTable({ rows, loading, onOpen }: { rows: Week[]; loading: boolean; onOpen: (w: Week) => void }) {
  return (
    <>
      <ul className="rows res-weekrows tinted" aria-label="Weeks, newest first">
        {rows.map((w) => (
          <li key={w.monday}>
            {/* axe label-content-name-mismatch: no aria-label; the name is the week's visible words, then the spoken
                summary (results_page.md section 7); the figures shown are not read twice (lane web8) */}
            <button type="button" className={`row res-week tn t-${shownTone(w.fig.potPct)}`} onClick={() => onOpen(w)}>
              <span className="row-mid">
                <b>{span(w.fig.from, w.fig.to)}{w.soFar ? " · so far" : w.fig.sessions < 5 ? ` · ${w.fig.sessions} session${w.fig.sessions === 1 ? "" : "s"}` : ""}</b>
                <span className="sr-only">: {w.said}</span>
                <span aria-hidden="true" className={!w.orders.length && !loading ? "res-noorders" : "muted"}>{loading ? "Orders loading…" : w.sentence}</span>
              </span>
              <span className="row-end num" aria-hidden="true">
                <b className={tp(w.fig.potPct)}>{sp(w.fig.potPct)}</b>
                <span className="res-spy">SPY {arrowPct(w.fig.spyPct)}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {/* desktop: the same weeks as the design system's table */}
      <table className="list res-weektable" aria-label="Week by week">
        <thead><tr><th>Week</th><th className="r">Pot</th><th className="r">SPY</th><th className="r">Same in SPY</th><th className="r">Below peak</th><th>Orders</th></tr></thead>
        <tbody>{rows.map((w) => (
          <tr key={w.monday}>
            <td><button type="button" className="res-weeklink" aria-label={`${span(w.fig.from, w.fig.to)}${w.soFar ? " · so far" : ""}: ${w.said}`} onClick={() => onOpen(w)}>{span(w.fig.from, w.fig.to)}{w.soFar ? " · so far" : ""}</button></td>
            <td className={`r num ${tp(w.fig.potPct)}`}>{sp(w.fig.potPct)}</td>
            <td className={`r num ${tp(w.fig.spyPct)}`}>{sp(w.fig.spyPct)}</td>
            <td className={`r num ${tp(w.fig.samePct)}`}>{w.fig.samePct === null ? "—" : sp(w.fig.samePct)}</td>
            <td className="r num">{pct1(w.fig.maxBelow)}</td>
            <td className={!w.orders.length && !loading ? "res-noorders" : "muted"}>{loading ? "…" : !w.orders.length ? "No orders this week."
              : [w.sold ? `${w.sold} sold` : "", w.bought ? `${w.bought} bought` : ""].filter(Boolean).join(" · ")}</td>
          </tr>))}</tbody>
      </table>
    </>
  );
}

function orderRow(o: Order) {
  return (
    <li key={o.key} className="res-order">
      <span className="res-order-side">{o.side === "sell" ? (o.stop ? "Stop-out" : "Sold") : "Bought"}</span>
      <b>{o.symbol}</b>
      <span className="num muted">{Number(o.qty.toFixed(4))} share{o.qty === 1 ? "" : "s"} at {px(o.avgPx)}{o.qty > 1 ? " avg" : ""}</span>
      {o.side === "sell" && o.reason && <span className="muted">{reasonText(o.reason)}</span>}
      <span className={`num res-order-r ${toneOf(o.pnl)}`}>{o.side === "sell" ? sm(o.pnl) : ""}</span>
    </li>
  );
}

/** The week sheet (results_page.md section 5): one row per order; the only place a single day appears. */
function WeekDetail({ w }: { w: Week }) {
  const days = [...new Set(w.orders.map((o) => o.session))];
  return (
    <div className="res-weekdetail">
      <p className="num">Pot {arrowPct(w.fig.potPct)} · SPY {arrowPct(w.fig.spyPct)}{w.fig.samePct !== null ? ` · Same in SPY ${arrowPct(w.fig.samePct)}` : ""}</p>
      {days.length > 0 && <p className="muted">Orders filled {days.map(wdm).join(", ")}</p>}
      {w.orders.length ? <ul className="res-orders" aria-label="Orders this week">{w.orders.map(orderRow)}</ul>
        : <p className="res-noorders">No orders this week.</p>}
      <h3>Day by day</h3>
      <ul className="res-days">
        {w.days.map((d, i) => {
          const before = i ? w.days[i - 1].pot : w.prev?.pot ?? null;
          const ch = before ? (d.pot / before - 1) * 100 : null;
          return <li key={d.session}><span>{wdm(d.session)}</span> <b className={`num ${tp(ch)}`}>{sp(ch)}</b></li>;
        })}
      </ul>
      <p><Link to="/activity">See these orders in Activity</Link></p>
    </div>
  );
}

/** What helped, what hurt: what each stock added in the period (lib/results.contributions). For a week or a month the
 *  book at the close before it is read too (kb_book with p_session). */
function HelpedHurt({ runId, period, orders, endBook, potUsd }: { runId: number; period: Period; orders: Order[] | null;
  endBook: ReturnType<typeof useQuery<Awaited<ReturnType<typeof api.book>>>>; potUsd: number }) {
  const at = period.prev?.session ?? null;
  const start = useQuery({ queryKey: ["book", runId, at], queryFn: () => api.bookAt(runId, at!), enabled: !!at, staleTime: STALE.immutable });
  const [all, setAll] = useState(false);
  const from = period.pts[0].session;
  const failed = endBook.isError ? endBook : start.isError ? start : null;
  const ready = endBook.data && orders && (!at || start.data);
  let body;
  if (failed) body = <ErrorState compact what="What each stock added" error={failed.error} retry={() => failed.refetch()} />;
  else if (!ready) body = <span className="sk" style={{ height: 120 }} role="status" aria-label="Loading" />;
  else {
    const cs = contributions(at ? start.data! : null, endBook.data!, orders!.filter((o) => o.session >= from));
    const hh = helpedHurt(cs);
    const sum = cs.reduce((a, c) => a + c.usd, 0);
    // A check before anything is shown: the stocks must add up to the pot's change, give or take cash and costs. When
    // they do not (a fill missing from the tape, a book row not written), no stock figure is shown rather than a wrong one.
    const potEnd = period.pts[period.pts.length - 1].pot;
    const off = Math.abs(sum - potUsd) > Math.max(100, 0.005 * potEnd);
    body = off ? <p className="muted">The stock figures for this period do not add up to the pot's change yet ({arrowMoney(sum)} against {arrowMoney(potUsd)}),
      so they are not shown yet.</p> : !cs.length ? <p className="muted">Nothing bought or held in this period.</p> : (
      <>
        <div className="res-hh">
          <HHList title="What helped" rows={hh.helped} none="No stock gained in this period." />
          <HHList title="What hurt" rows={hh.hurt} none="No stock lost in this period." />
        </div>
        {hh.all.length > hh.helped.length + hh.hurt.length && (
          <button type="button" className="linkish" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Hide the list" : `See all ${hh.all.length} stocks`}</button>
        )}
        {all && <HHList title="Every stock" rows={hh.all} none="" />}
        {Math.abs(sum - potUsd) >= 1 && <p className="muted res-note">The stocks add up to {arrowMoney(sum)}; the pot changed {arrowMoney(potUsd)}. The rest is cash and costs.</p>}
      </>
    );
  }
  return (
    <section className="card res-helped" aria-labelledby="hh-h">
      <h2 id="hh-h">What helped, what hurt</h2>
      <p className="muted res-note">Since bought, or until sold, in this period.</p>
      {body}
    </section>
  );
}

function HHList({ title, rows, none }: { title: string; rows: Contribution[]; none: string }) {
  return (
    <div>
      <h3>{title}</h3>
      {rows.length ? <ul className="res-hhlist">{rows.map((c) => (
        <li key={c.symbol}><b>{c.symbol}</b>{c.state === "sold" && <span className="muted"> sold</span>}
          <span className={`num res-hh-usd ${toneOf(c.usd)}`}>{sm(c.usd)}</span>
          <span className="num muted">{c.pct === null ? "" : arrowPct(c.pct)}</span></li>))}</ul>
        : <p className="muted">{none}</p>}
    </div>
  );
}
