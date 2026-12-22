// v4 Activity (docs/design/mobile_first_v4.md, "Activity"; was Tape): what Kaibot did and passed on, newest first,
// grouped by day. One row per event: what happened, one plain sentence why, one number. A tap opens the row's sheet:
// the full "why", prices, the counterfactual, the agent room's transcript and the trade. Test-only (shadow) rows are
// off by default; the "Test only" chip turns them on (Product, 16 Nov 2026). Today's halts are listed as alerts.
import "./activity.css";
import { CLOSED_NOTE, type Filter, ICON, type Row, type RowSheet, cleanSymbol, emptyText, sheetOf, showParam } from "../lib/activityview";
import { useActivity } from "../lib/useActivity";
import { Fragment, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PortfolioSeg } from "../components/SegLinks";
import { engineChip, useRunCtx } from "../components/Shell";
import { RoomBySignal } from "../components/Room";
import { type Experiment, experimentView, findExperiment } from "../lib/experiment";
import { HaltSheetBody } from "../components/HaltChip";
import { Sheet } from "../components/Sheet";
import { Skeleton } from "../components/Skeleton";
import { Empty, ErrorState } from "../components/States";
import { NAME } from "../brand/brand";
import { SystemTile, tint } from "../components/StockBadge";
import { SideTile } from "../components/Tone";

export { atWords, sharedTimes } from "../lib/activityview";

export function Tape() {
  const { run, overview } = useRunCtx();
  // N10 (#724): "Since you last looked" opens a row here: ?show=<filter> picks the chip, ?at=<ts> opens that row once
  // N7-12 (#1675): the chip is in the address from then on (?show=orders; All has none), replaced so it adds no history
  // entry: back from a row's page, a reload or a shared link keeps it
  const [params, setParams] = useSearchParams();
  const filter = showParam(params.get("show"));
  const setFilter = (k: Filter) => setParams((p) => {
    const q = new URLSearchParams(p);
    if (k === "all") q.delete("show"); else q.set("show", k);
    return q;
  }, { replace: true, preventScrollReset: true });
  const [at, setAt] = useState(() => params.get("at"));
  // #1333 e: ?symbol=PG (the stock sheet's "Orders for PG") shows that stock's rows only, until cleared
  // S7-22 (#1657): and a search field beside the chips: the rows of the stocks whose ticker starts with what is typed
  const [symbol, setSymbolRaw] = useState(() => params.get("symbol")?.trim().toUpperCase().slice(0, 12) || null);
  const setSymbol = (v: string | null) => setSymbolRaw(cleanSymbol(v));
  const [testOnly, setTestOnly] = useState(false);
  const [open, setOpen] = useState<Row | null>(null);
  const a = useActivity({ run, overview, filter, symbol, testOnly, engine: (events) => engineChip(overview, run, events) });
  const { q, rows, loading } = a;
  useEffect(() => {
    if (!at || loading) return;
    const r = rows.find((x) => x.ts === at || Date.parse(x.ts) === Date.parse(at) || (x.kind === "item" && Date.parse(x.it.ts) === Date.parse(at)));
    if (r) setOpen(r);
    setAt(null);
  }, [at, loading]); // eslint-disable-line react-hooks/exhaustive-deps
  const sheet = open ? sheetOf(open) : null;
  return (
    <>
      <section aria-labelledby="act-h" className="pos-head">
        <h1 id="act-h" className="page-title">Portfolio</h1>
        {/* page map v6 (#1600): Activity is Portfolio's third segment */}
        <PortfolioSeg at="activity" />
        <p className="muted desk-only" style={{ margin: 0 }}>What {NAME} did, and what it passed on.</p>
        <div className="act-tools">
          <div className="seg" role="group" aria-label="Show">
            {a.filters.map(([k, l]) => <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
          </div>
          <span className="act-search">
            <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round"><path d="M10.5 17 A6.5 6.5 0 1 0 10.5 4 A6.5 6.5 0 1 0 10.5 17 Z M15.5 15.5 L20 20" /></svg>
            <input type="search" value={symbol ?? ""} onChange={(e) => setSymbol(e.target.value)} placeholder="Stock" aria-label="Find a stock"
              autoCapitalize="characters" autoCorrect="off" spellCheck={false} enterKeyHint="search" maxLength={12} />
            {symbol && <button type="button" className="act-search-x" onClick={() => setSymbol(null)} aria-label={`Only ${symbol}: show every stock`}><span aria-hidden="true">×</span></button>}
          </span>
          {(a.testOnlyN > 0 || testOnly) && <button type="button" className="chip-btn" aria-pressed={testOnly} onClick={() => setTestOnly(!testOnly)}
            title="Rules that are only measured, never traded">Test only{a.testOnlyN ? ` · ${a.testOnlyN}` : ""}</button>}
        </div>
      </section>
      {a.lastPlan && <p className="muted last-plan" style={{ margin: "0 0 var(--sp-2)" }}>{a.lastPlan}</p>}
      {q.isPending ? <Skeleton /> : q.isError ? <ErrorState compact what="The activity" error={q.error} retry={() => q.refetch()} /> : !rows.length ? (
        <Empty next={a.emptyNext} action={!a.any && run.kind === "paper" ? <Link to="/rule">What the rule does ›</Link> : undefined}>{emptyText({ replay: run.kind === "replay", symbol, any: a.any })}</Empty>
      ) : (
        <ul className="act-rows tinted" aria-label={a.label}>
          {a.shown.map(({ r, v, symbol: sym, side, tone: t, alert, line, day: d, last }, i) => (
            <li key={`${r.kind}-${r.ts}-${i}`} className={`${d ? "day-first" : ""}${last ? " day-last" : ""}`}>
              {d && <h2 className="day-head">{d.date}{d.time && <span className="day-sum day-time"> · {d.time}</span>}{d.sum && <span className="day-sum"> · {d.sum}</span>}</h2>}
              <button type="button" className={`row ${alert ? "alert" : ""}${t && t !== "grey" ? ` tn t-${t}` : ""}`} style={sym ? tint(sym) : undefined} aria-haspopup="dialog" onClick={() => setOpen(r)}>
                {/* the company's tile when the row is about a stock; a neutral icon tile otherwise, so the column lines up */}
                {sym ? <SideTile symbol={sym} side={side} size={40} />
                  : <SystemTile size={40} tone={`${v.icon} t-${t}`}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d={ICON[v.icon]} /></svg></SystemTile>}
                <span className="row-mid"><b>{v.head}</b><span className="muted">{line}</span></span>
                {/* the tone (and its arrow) on the figure itself: on the column it was a flex item of its own, above the figure */}
                {v.value && <span className="row-end num">{v.result && <span className="sr-only">result </span>}<b className={v.valueTone || undefined}>{v.value}</b></span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {q.hasNextPage && <p><button disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>{q.isFetchingNextPage ? "Loading…" : "Older"}</button></p>}
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={sheet?.title ?? ""}>
        {open && sheet && (open.kind === "halt" ? <HaltSheetBody h={open.h} /> : <RowSheetBody s={sheet} exp={sheet.rule ? findExperiment(sheet.rule, a.exps) : null} />)}
      </Sheet>
    </>
  );
}

/** A row's sheet (lib/activityview.sheetOf): its sentences, its figures, the fills or planned orders, and where to go on. */
function RowSheetBody({ s, exp }: { s: RowSheet; exp: Experiment | null }) {
  const small = { fontSize: "var(--t-sm)" };
  return (
    <>
      {exp && <p style={{ margin: "0 0 var(--sp-3)" }}><span className="tag info exp-pill">{experimentView(exp).text}</span></p>}
      {s.text.map((p) => <p key={p.t} className={p.muted ? "muted" : undefined}>{p.t}</p>)}
      {s.rows.length > 0 && <div className="kv">{s.rows.map((r) => <Fragment key={r.k}><span>{r.k}</span><span /><span className={`v${r.num ? " num" : ""}${r.tone ? ` ${r.tone}` : ""}`}>{r.v}</span></Fragment>)}</div>}
      {s.list && <>
        {s.list.title && <h3 style={{ fontSize: "var(--t-sm)", margin: "var(--sp-4) 0 var(--sp-1)" }}>{s.list.title}</h3>}
        <ul className="order-fills num">{s.list.items.map(([b, t, m], i) => <li key={i}>{b && <><b>{b}</b>{" "}</>}{t} <span className="muted">· {m}</span></li>)}</ul>
      </>}
      {s.closed && <p className="muted" style={small}>{CLOSED_NOTE[0]}<Link to="/positions">{CLOSED_NOTE[1]}</Link>{CLOSED_NOTE[2]}</p>}
      {s.notes.map((n) => <p key={n.t} className="muted" style={small} title={n.code ? "engine codes" : undefined}>{n.t}</p>)}
      {s.roomSignal !== null && <RoomBySignal signalId={s.roomSignal} />}
      {s.tradeId && <Link to={`/positions/${s.tradeId}`} className="btn sheet-cta">Full trade details</Link>}
    </>
  );
}
