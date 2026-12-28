// v4 Activity (docs/design/mobile_first_v4.md, "Activity"; was Tape): what Kaibot did and passed on, newest first,
// grouped by day. One row per event: what happened, one plain sentence why, one number. A tap opens the row's sheet:
// the full "why", prices, the counterfactual, the agent room's transcript and the trade. Test-only (shadow) rows are
// off by default; the "Test only" chip turns them on (Product, 16 Nov 2026). Today's halts are listed as alerts.
import "./activity.css";
import { Cross, Go } from "../components/Signs";
import { CLOSED_NOTE, type Filter, ICON, type Row, type RowSheet, type Shown, cleanSymbol, emptyText, rowKey, sheetOf, showParam } from "../lib/activityview";
import { usePortfolio } from "../lib/usePortfolio";
import { money } from "../lib/fmt";
import { ListCard, ListLoading, ListRow, SectionHead } from "../components/Cards";
import "../components/stockparts.css";
import { useActivity } from "../lib/useActivity";
import { Fragment, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PortfolioSeg } from "../components/SegLinks";
import { engineChip, useRunCtx } from "../components/Shell";
import { RoomBySignal } from "../components/Room";
import { type Experiment, findExperiment } from "../lib/experiment";
import { experimentView } from "../lib/experimentwords";
import { HaltSheetBody } from "../components/HaltChip";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Sheet } from "../components/Sheet";
import { Empty, ErrorState } from "../components/States";
import { NAME } from "../brand/brand";
import { SideTile } from "../components/Tone";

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
  const askAt = params.get("at"), askSym = params.get("symbol");
  const [at, setAt] = useState(askAt), [askedAt, setAskedAt] = useState(askAt);
  // #1333 e: ?symbol=PG (the stock sheet's "Orders for PG") shows that stock's rows only, until cleared
  // S7-22 (#1657): and a search field beside the chips: the rows of the stocks whose ticker starts with what is typed
  const [symbol, setSymbolRaw] = useState(() => cleanSymbol(askSym)), [askedSym, setAskedSym] = useState(askSym);
  // audit 8, round 13: the page is kept (and built ahead), so a link that comes later counts too. What it asked is taken
  // out of the address once done (the row opened, the field changed): the same link works a second time
  if (askAt !== askedAt) { setAskedAt(askAt); if (askAt) { setAt(askAt); setSymbolRaw(cleanSymbol(askSym)); } } // the row it names may be of another stock
  if (askSym !== askedSym) { setAskedSym(askSym); if (askSym !== null) setSymbolRaw(cleanSymbol(askSym)); } // "?symbol=" asks for every stock
  const done = (k: "at" | "symbol") => { if (params.has(k)) setParams((p) => { const q = new URLSearchParams(p); q.delete(k); return q; }, { replace: true, preventScrollReset: true }); };
  const setSymbol = (v: string | null) => { setSymbolRaw(cleanSymbol(v)); done("symbol"); };
  const [testOnly, setTestOnly] = useState(false);
  const [tapped, setOpen] = useState<Row | null>(null);
  const a = useActivity({ run, overview, filter, symbol, testOnly, engine: (events) => engineChip(overview, run, events) });
  const { q, rows, loading } = a;
  useEffect(() => {
    if (!at || loading) return;
    const r = rows.find((x) => x.ts === at || Date.parse(x.ts) === Date.parse(at) || (x.kind === "item" && Date.parse(x.it.ts) === Date.parse(at)));
    if (!r && q.isFetching) return; // the rows of an earlier visit: the one it names may be on its way (R42-PHONE-1)
    if (r) setOpen(r);
    setAt(null);
    done("at");
  }, [at, loading, q.isFetching]); // eslint-disable-line react-hooks/exhaustive-deps
  const open = tapped && (rows.find((r) => rowKey(r) === rowKey(tapped)) ?? tapped), sheet = open ? sheetOf(open) : null; // the sheet follows its row
  return (
    <>
      <section aria-labelledby="act-h" className="pos-head">
        <h1 id="act-h" className="page-title">Portfolio</h1>
        <ErrorBoundary name="Portfolio count" fallback={() => null}><PortfolioCount /></ErrorBoundary>
        {/* page map v6 (#1600): Activity is Portfolio's third segment */}
        <PortfolioSeg at="activity" />
        <p className="muted desk-only" style={{ margin: 0 }}>What {NAME} did, and what it passed on.</p>
        <div className="act-tools">
          <div className="act-filters" role="group" aria-label="Show">
            {a.filters.map(([k, l]) => <button key={k} type="button" className="chip-btn" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
          </div>
          <span className="act-search">
            <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round"><path d="M10.5 17 A6.5 6.5 0 1 0 10.5 4 A6.5 6.5 0 1 0 10.5 17 Z M15.5 15.5 L20 20" /></svg>
            <input type="search" value={symbol ?? ""} onChange={(e) => setSymbol(e.target.value)} placeholder="Stock" aria-label="Find a stock"
              autoCapitalize="characters" autoCorrect="off" spellCheck={false} enterKeyHint="search" maxLength={12} />
            {symbol && <button type="button" className="act-search-x" onClick={() => setSymbol(null)} aria-label={`Only ${symbol}: show every stock`}><Cross /></button>}
          </span>
          {(a.testOnlyN > 0 || testOnly) && <button type="button" className="chip-btn" aria-pressed={testOnly} onClick={() => setTestOnly(!testOnly)}
            title="Rules that are only measured, never traded">Test only{a.testOnlyN ? ` · ${a.testOnlyN}` : ""}</button>}
        </div>
      </section>
      {a.lastPlan && <p className="muted last-plan" style={{ margin: "0 0 var(--sp-2)" }}>{a.lastPlan}</p>}
      {q.isPending ? <ListLoading rows={7} label="Loading the activity" /> : q.isError && !q.data ? <ErrorState compact what="The activity" error={q.error} retry={() => q.refetch()} /> : !rows.length ? (
        <Empty next={a.emptyNext} action={!a.any && run.kind === "paper" ? <Link to="/rule">What the rule does<Go /></Link> : undefined}>{emptyText({ replay: run.kind === "replay", symbol, any: a.any })}</Empty>
      ) : (
        <div role="region" aria-label={a.label} className="act-days">
          {days(a.shown).map((d) => (
            <section key={d.key} aria-label={d.date} className="act-day"><SectionHead count={d.sum}>{d.date}</SectionHead>
              <ListCard label={`Activity of ${d.date}`}>{d.rows.map(({ r, v, symbol: sym, side, tone: t, line, time }, i) => (
                /* the company's tile when the row is about a stock; an icon otherwise. The words name the stock */
                <ListRow key={`${r.kind}-${r.ts}-${i}`} onPress={() => setOpen(r)} chevron={false} title={v.head} sub={<span className="sp-one">{line}</span>}
                  lead={sym ? <SideTile symbol={sym} side={side} size={40} /> : undefined} icon={sym ? undefined : ICON[v.icon]} tone={t ?? "grey"}
                  end={<span className="sp-end num">{v.value && (v.result ? <span><span className="sr-only">result </span><span className={`sp-chg ${v.valueTone}`}>{v.value}</span></span> : <b className={v.valueTone || undefined}>{v.value}</b>)}{" "}<small>{time}</small></span>} />))}</ListCard></section>))}
          {a.stale && <p className="muted" role="status">The activity can't be read again right now. These are the rows read before. <button type="button" onClick={a.reread}>Try again</button></p>}
          <p className="muted act-times">Times are yours. Tap a row for New York time.</p>
        </div>
      )}
      {q.hasNextPage && <p><button disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>{q.isFetchingNextPage ? "Loading…" : "Older"}</button></p>}
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={sheet?.title ?? ""}>
        {open && sheet && (open.kind === "halt" ? <HaltSheetBody h={open.h} /> : <RowSheetBody s={sheet} exp={sheet.rule ? findExperiment(sheet.rule, a.exps) : null} />)}
      </Sheet>
    </>
  );
}

/** The rows of one day together. */
function days(shown: Shown[]): { key: number; date: string; sum: string | null; rows: Shown[] }[] {
  const out: { key: number; date: string; sum: string | null; rows: Shown[] }[] = [];
  for (const s of shown) { if (s.day) out.push({ key: out.length, date: s.day.date, sum: s.day.sum, rows: [] }); out[out.length - 1].rows.push(s); }
  return out;
}
/** "20 open · $75,676.90 invested", as on the other two segments. */
function PortfolioCount() {
  const { run, overview } = useRunCtx(), v = usePortfolio(run, overview, "open", 0);
  return <p className="muted num" style={{ margin: 0 }}>{v.countKnown ? `${v.count}${v.held ? ` · ${money(v.invested)} invested` : ""}` : "\u00a0"}</p>;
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
      {s.closed && <p className="muted" style={small}>{CLOSED_NOTE[0]}<Link to="/positions?show=closed">{CLOSED_NOTE[1]}</Link>{CLOSED_NOTE[2]}</p>}
      {s.notes.map((n) => <p key={n.t} className="muted" style={small} title={n.code ? "engine codes" : undefined}>{n.t}</p>)}
      {s.roomSignal !== null && <RoomBySignal signalId={s.roomSignal} />}
      {s.tradeId && <Link to={`/positions/${s.tradeId}`} className="btn sheet-cta">Full trade details</Link>}
    </>
  );
}
