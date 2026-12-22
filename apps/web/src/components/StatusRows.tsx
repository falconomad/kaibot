// v4 Home (docs/design/mobile_first_v4.md, "Home" and mockups/v4/home.png): status rows that open sheets, the paper
// pot, top holdings and a Details section. One thing per screen: the pot; the facts above it stay visible (a halt, the
// engine being off, the experiment), and their explanations sit one tap away in a bottom sheet.
import { flushSync } from "react-dom";
import { openWhenReady, shareTile, useSharedName } from "../lib/sharedTile";
import { QueryClientContext } from "@tanstack/react-query";
import { Suspense, lazy, memo, useContext, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { Overview, Run } from "../lib/api";
import { money, px, signedMoney } from "../lib/fmt";
import { type HoldingRowData, movers } from "../lib/holdrows";
import { type HomeFactsInput, type Say, type StatusFact, type StatusTone as Tone, homeFacts, newRunFact, noDecisionFacts } from "../lib/statusrows";
import { ExperimentSheetBody } from "./Experiment";
import { Sheet } from "./Sheet";
import { StockBadge, tint } from "./StockBadge";
import { DayChange } from "./Marks";
import { Tick } from "./Tick";
import type { Freshness } from "../lib/freshness";
import { FreshNote } from "./Fresh";

export { holdingRows, movers } from "../lib/holdrows";
export type { HoldingRowData } from "../lib/holdrows";
export { allRed } from "../lib/statusrows";

/** One status row: the fact in a few words; the explanation opens in a sheet. */
export function StatusRow({ tone, text, title, children, phoneDup = false }: { tone: Tone; text: ReactNode; title: string; children: ReactNode;
  /** v4 PR 6: the phone halt bar already says this on every page, so on phones the row is not shown a second time. */
  phoneDup?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div role={tone === "breach" ? "alert" : tone === "warn" ? "status" : undefined} className={phoneDup ? "dup-phone" : undefined}>
      <button type="button" className={`status-row ${tone}`} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        {tone === "breach" && <i className="status-dot" aria-hidden="true" />}
        <span className="status-text">{text}</span>
        <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={title}>{children}</Sheet>
    </div>
  );
}

/** N2: the steps after a damaged-journal stop, in the lazy trading-state chunk (shown only inside the row's sheet). */
const JournalSteps = lazy(() => import("./TradingState").then((m) => ({ default: m.JournalSteps })));

/** One fact of lib/statusrows.ts as a row; its explanation, paragraph by paragraph, in the sheet. */
function FactRow({ f }: { f: StatusFact }) {
  return (
    <StatusRow tone={f.tone} phoneDup={f.dup} title={f.title} text={f.more || f.review ? <>{f.text}{f.more ? <span className="muted"> · {f.more}</span> : null}{f.review && <span className="status-review">{f.review}</span>}</> : f.text}>
      {f.body.map((b, i) => <Said key={i} b={b} />)}
    </StatusRow>
  );
}
function Said({ b }: { b: Say }) {
  if ("list" in b) return <ul className="sheet-list">{b.list.map((t) => <li key={t}>{t}</li>)}</ul>;
  if ("to" in b) return <p><Link to={b.to}>{b.label}</Link></p>;
  if ("href" in b) return <p><a href={b.href} target="_blank" rel="noopener noreferrer">{b.label}<span className="sr-only"> (opens in a new tab)</span></a></p>;
  if ("journal" in b) return <Suspense fallback={null}><JournalSteps stops={b.journal} /></Suspense>;
  if ("experiment" in b) return <ExperimentSheetBody e={b.experiment} md={b.md} />;
  // `word` in a sentence is a command or a path
  const parts = b.p.split("`");
  return <p className={b.muted ? "muted" : undefined} style={b.small ? { fontSize: "var(--t-sm)" } : undefined} title={b.hint}>
    {parts.map((x, i) => (i % 2 ? <code key={i} className="num">{x}</code> : x))}</p>;
}

/** The rows above the pot (lib/statusrows.ts homeFacts). Never hidden; only their explanations are.
 *  Memoised: a streamed price re-renders Home about once a second and none of these rows depends on it. Of the engine
 *  chip only `asleep` and `note` are read here (its `sub` counts seconds). */
export const HomeStatus = memo(function HomeStatus(p: HomeFactsInput) {
  const rows = homeFacts(p);
  return rows.length ? <div className="status-rows">{rows.map((f) => <FactRow key={f.key} f={f} />)}</div> : null;
}, (a, b) => a.run === b.run && a.overview === b.overview && a.risk === b.risk && a.engineLive === b.engineLive && a.book === b.book
  && a.events === b.events && a.engine?.asleep === b.engine?.asleep && a.engine?.note === b.engine?.note && a.engine?.late === b.engine?.late);

/** A skipped decision, late prices or a corporate action, on Home and Safety (lib/statusrows.ts noDecisionFacts). */
export const noDecisionRows = (...a: Parameters<typeof noDecisionFacts>): ReactNode[] => noDecisionFacts(...a).map((f) => <FactRow key={f.key} f={f} />);

/** Stakeholder, 16 Nov 2026: an ended run is on screen while a newer run is scheduled (or already running). One row
 *  says so; its sheet can switch to the new run. */
export function NewRunRow({ next, overview, onShow }: { next: Run; overview: Overview; onShow?: () => void }) {
  const f = newRunFact(next, overview);
  return (
    <div className="status-rows">
      <StatusRow tone="info" title={f.title} text={f.text}>
        {f.body.map((b, i) => <Said key={i} b={b} />)}
        {onShow && <button type="button" className="primary sheet-cta" onClick={onShow}>Show the new run</button>}
      </StatusRow>
    </div>
  );
}

// ---------------------------------------------------------------- top holdings

export function TopHoldings({ rows, max, top = 3, waiting = false, from, fresh, none }: { rows: HoldingRowData[]; max: number | null; top?: number;
  /** what stands in place of an empty list (lib/startover noHoldings, #1971) */ none?: { title: string; line: string };
  /** #604: how fresh the rows' figures are (lib/freshness.ts bookFreshness); nothing shows while they are live */ fresh?: Freshness | null;
  /** The first live prices are on their way: keep the place of each book row's "today" line. */ waiting?: boolean;
  /** Where the book rows' figures come from ("live" or "close"), for Tick: a change of source does not tint. */ from?: string }) {
  const moved = movers(rows, top);
  return (
    <section aria-labelledby="hold-top-h" className="home-holdings">
      <Link to="/positions" className="home-section-link">
        <h2 id="hold-top-h">{rows.length ? `Holding ${rows.length}${max ? ` of ${max}` : ""}` : none?.title ?? "Holdings"}</h2>
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
      </Link>
      {rows.length > 0 && <FreshNote f={fresh} what="Holdings" />}
      {rows.length > 0 && moved && <p className="muted hold-sub">Today&apos;s biggest moves</p>}
      {rows.length ? (<>
        <ul className="hold-rows">
          {(moved ?? rows.slice(0, top)).map((r) => (
            <HoldRow key={r.key} r={r} waiting={waiting && !!r.book} from={from} />
          ))}
        </ul>
        {rows.length > top && <p className="hold-all"><Link to="/positions">See all {rows.length} ›</Link></p>}
      </>) : none?.line ? <p className="muted" style={{ margin: 0, fontSize: "var(--t-sm)" }}>{none.line}</p> : null}
    </section>
  );
}

/** One holding row. Memoised on its data (plain values, compared as JSON): a streamed price re-renders only the rows
 *  whose figures moved, never the whole list. */
const HoldRow = memo(function HoldRow({ r, waiting, from }: { r: HoldingRowData; waiting: boolean; from?: string }) {
  const nav = useNavigate();
  // D7-1 (#1660): a row that opens its position page names its tile and ticker for the shared move, committed before the
  // navigation's transition takes its picture of the old page (lib/sharedTile.ts)
  const opens = r.to.startsWith("/positions/");
  const tileVt = useSharedName(r.symbol, "tile", r.key), symVt = useSharedName(r.symbol, "sym", r.key);
  const client = useContext(QueryClientContext); // none in a static render: then it simply navigates
  const open = () => {
    if (!opens || !client) { nav(r.to); return; }
    flushSync(() => shareTile(r.symbol, r.key));
    // the position's data first (at most 300 ms, the page stays meanwhile), so its header is in the transition's picture
    void openWhenReady(client, r.to.split("/")[2], () => nav(r.to));
  };
  return (
    <li>
      <button type="button" className="hold-row" style={tint(r.symbol)} onClick={open}>
        <StockBadge symbol={r.symbol} size={40} vt={tileVt} />
        <span className="hold-mid"><b style={symVt}>{r.symbol}</b>
          {r.bar ? <PriceBar {...r.bar} /> : r.sub ? <span className="muted">{r.sub}</span> : null}</span>
        <span className="hold-end num"><b><Tick value={r.value} from={from}>{money(r.value)}</Tick></b>
          {r.gain !== null && <Tick value={r.gain} from={from} className={r.gain > 0 ? "gain" : r.gain < 0 ? "loss" : "flat"}>{signedMoney(r.gain)}</Tick>}
          <DayChange pct={r.day} waiting={waiting} note={r.note} /></span>
      </button>
    </li>
  );
}, (a, b) => JSON.stringify(a) === JSON.stringify(b));

/** Where the price is between the stop and the target. */
function PriceBar({ stop, now, target }: { stop: number; now: number; target: number }) {
  const at = Math.max(0, Math.min(1, (now - stop) / (target - stop)));
  return (
    <span className="pbar" role="img" aria-label={`Price ${px(now)} between stop ${px(stop)} and target ${px(target)}`}>
      <i style={{ left: `${at * 100}%` }} />
    </span>
  );
}
