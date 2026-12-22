// #1321 (UI-03, audit 5): Results replaces Report (docs/design/results_page.md). The week is the unit, because the rule
// decides once a week: a day is only ever a row inside a week (the week sheet's "Day by day").
// Data: lib/results.ts (pure). Until kb_results (#1349) is applied, the weeks and the stocks come from kb_equity_series,
// kb_results_orders (0100; kb_tape, paged, while it is missing), kb_book_closed and kb_book; nothing is invented when one
// of them is missing.
import type { ReactNode } from "react";
import type { Tone } from "../components/Tone";
import "../components/tones.css";
import { RunBadges } from "../profiles/RunBadges";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { SAME_NOTE, arrowMoney, arrowPct, span, wdm, type Contribution, type Order, type Period, type PeriodKey, type Week } from "../lib/results";
import "./results.css";
import { RESULT_WORDS, type ResultsReady, pct1, shownTone, sm, sp, toneOf, tp, useHelpedHurt, useResults, weekName } from "../lib/useResults";
import { useRunCtx } from "../components/Shell";
import { ErrorState } from "../components/States";
import { Sheet } from "../components/Sheet";
import { PotChart } from "../components/PotChart";
import { DownloadBlock, DownloadCard } from "../components/Download";
import { DOWNLOAD_WORDS } from "../lib/useStatement";
import { reasonText } from "../lib/multiday";
import { px } from "../lib/fmt";

export function Results() {
  const { run, overview } = useRunCtx();
  // N7-12 (#1675): the period is in the address (?period=month), replaced so it adds no history entry; a reload or a
  // shared link keeps it
  const [params, setParams] = useSearchParams();
  const asked = params.get("period");
  const pick: PeriodKey | null = asked === "week" || asked === "month" || asked === "run" ? asked : null;
  const setPick = (k: PeriodKey) => setParams((p) => { const q = new URLSearchParams(p); q.set("period", k); return q; }, { replace: true, preventScrollReset: true });
  const [week, setWeek] = useState<Week | null>(null);
  const [dl, setDl] = useState(false);

  const r = useResults(run, overview, pick);
  const title = <><Link to="/more" className="back phone-only">‹ More</Link><h1 className="page-title">Results</h1><RunBadges run={run} /></>;
  // Never back to the skeleton by itself after an error: only Try again asks once more.
  if (r.state === "error") return <>{title}<ErrorState what="The pot by day" error={r.series.error} retry={() => void r.series.refetch()} /></>;
  if (r.state === "loading") return <>{title}<ResultsSkeleton /></>;
  if (r.state === "empty") return <>{title}<section className="card res-first" aria-label="Results"><p>{r.text}</p></section></>;
  const { paper, series, orderQ, runStart, ps, key, period, fig, shownWeeks, nOrders, line } = r;

  return (
    <>
      {title}
      {r.ended && <p className="res-ended" role="status">{r.ended}</p>}
      {run.kind === "replay" && <p className="muted res-note">{RESULT_WORDS.replay}</p>}

      <PeriodSwitch ps={ps} value={key} label={r.label} onPick={setPick} />
      <p className="res-period">{period.label}</p>
      {!ps[1].enabled && <p className="muted res-note">{RESULT_WORDS.short}</p>}

      <section className="card res-figs" aria-label="Figures">
        <Tile tone={shownTone(fig.potPct)} label="Pot" value={sp(fig.potPct)} sub={<span className={toneOf(fig.potUsd)}>{sm(fig.potUsd)}</span>} t={tp(fig.potPct)} />
        <Tile tone="spy" label="Same amount in SPY" value={fig.samePct === null ? "—" : sp(fig.samePct)} sub={fig.sameUsd === null ? "not known for this run" : arrowMoney(fig.sameUsd)}
          t={tp(fig.samePct)} info={SAME_NOTE} />
        <Tile tone="blue" label="Below peak" value={r.below.value} sub={r.below.sub} t="flat" bar={r.below.bar} />
        {/* colour v6 (approved prototype): the period's orders; SPY fully invested keeps its figure in the line below and in the chart */}
        <Tile tone="violet" label="Orders" value={nOrders === null ? "—" : String(nOrders.sold + nOrders.bought)} t="flat"
          sub={nOrders === null ? (orderQ.isError ? "not loaded" : "loading") : <><span className="res-b">{nOrders.bought} bought</span> · <span className="res-s">{nOrders.sold} sold</span></>} />
      </section>
      <p className="res-cmp" title={SAME_NOTE}>{r.cmp} <span className="muted num">{r.spyFull}</span></p>
      {r.gapNote && <p className="muted res-note" role="note">{r.gapNote}</p>}

      <section className="card res-chart" aria-label="Pot over the period">
        {period.pts.length < 2 ? <p className="muted">{RESULT_WORDS.oneClose}</p> : (
          <PotChart {...r.chart} benchmark="same" views endLine={line} />
        )}
      </section>

      <section className="res-weeks" aria-labelledby="wk-h">
        <h2 id="wk-h">Week by week</h2>
        {orderQ.isError && <ErrorState compact what="The orders of each week" error={orderQ.error} retry={() => orderQ.refetch()} />}
        {orderQ.data && !orderQ.data.complete && <p className="muted res-note">{RESULT_WORDS.partial}</p>}
        <WeekTable rows={shownWeeks} loading={orderQ.isPending && !!runStart} onOpen={setWeek} />
      </section>

      {paper && <HelpedHurt runId={run.id} r={r} />}

      {/* S7-23 (#1679): "Against the test" is on Rule › Evidence; here the files of the newest month (#1290), and the
          statement of any month in a sheet, so the page ends after what helped and what hurt */}
      <DownloadCard run={run} series={series.data} onOpen={() => setDl(true)} />
      <Sheet open={dl} onClose={() => setDl(false)} title={DOWNLOAD_WORDS.sheet}>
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
function PeriodSwitch({ ps, value, label, onPick }: { ps: Period[]; value: PeriodKey; label: Record<PeriodKey, string>; onPick: (k: PeriodKey) => void }) {
  const on = ps.filter((p) => p.enabled);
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
                <b>{weekName(w, span(w.fig.from, w.fig.to))}</b>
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
        <thead><tr><th>Week</th><th className="r">Pot</th><th className="r res-spy">SPY</th><th className="r">Same in SPY</th><th className="r">Below peak</th><th>Orders</th></tr></thead>
        <tbody>{rows.map((w) => (
          <tr key={w.monday} className={`t-${shownTone(w.fig.potPct)}`}>
            <td><button type="button" className="res-weeklink" aria-label={`${span(w.fig.from, w.fig.to)}${w.soFar ? " · so far" : ""}: ${w.said}`} onClick={() => onOpen(w)}>{span(w.fig.from, w.fig.to)}{w.soFar ? " · so far" : ""}</button></td>
            <td className="r num"><b className={`res-pill ${tp(w.fig.potPct)}`}>{sp(w.fig.potPct)}</b></td>
            <td className={`r num ${tp(w.fig.spyPct)}`}>{sp(w.fig.spyPct)}</td>
            <td className={`r num ${tp(w.fig.samePct)}`}>{w.fig.samePct === null ? "—" : sp(w.fig.samePct)}</td>
            <td className="r num">{pct1(w.fig.maxBelow)}</td>
            <td className={!w.orders.length && !loading ? "res-noorders" : "muted"}>{loading ? "…" : !w.orders.length ? RESULT_WORDS.noOrders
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
        : <p className="res-noorders">{RESULT_WORDS.noOrders}</p>}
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

/** What helped, what hurt (lib/useResults.useHelpedHurt). */
function HelpedHurt({ runId, r }: { runId: number; r: ResultsReady }) {
  const h = useHelpedHurt(runId, r);
  const [all, setAll] = useState(false);
  const body = h.state === "error" ? <ErrorState compact what="What each stock added" error={h.failed.error} retry={() => h.failed.refetch()} />
    : h.state === "loading" ? <span className="sk" style={{ height: 120 }} role="status" aria-label="Loading" />
    : h.state === "off" ? <p className="muted">{h.text}</p> : h.state === "none" ? <p className="muted">{RESULT_WORDS.noHold}</p> : (
      <>
        <div className="res-hh">
          <HHList title="What helped" rows={h.hh.helped} none="No stock gained in this period." />
          <HHList title="What hurt" rows={h.hh.hurt} none="No stock lost in this period." />
        </div>
        {h.hh.all.length > h.hh.helped.length + h.hh.hurt.length && (
          <button type="button" className="linkish" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Hide the list" : `See all ${h.hh.all.length} stocks`}</button>
        )}
        {all && <HHList title="Every stock" rows={h.hh.all} none="" />}
        {h.rest && <p className="muted res-note">{h.rest}</p>}
      </>
    );
  return (
    <section className="card res-helped" aria-labelledby="hh-h">
      <h2 id="hh-h">What helped, what hurt</h2>
      <p className="muted res-note">{RESULT_WORDS.helped}</p>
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
