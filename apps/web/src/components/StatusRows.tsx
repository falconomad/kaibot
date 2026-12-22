// v4 Home (docs/design/mobile_first_v4.md, "Home" and mockups/v4/home.png): status rows that open sheets, the paper
// pot, top holdings and a Details section. One thing per screen: the pot; the facts above it stay visible (a halt, the
// engine being off, the experiment), and their explanations sit one tap away in a bottom sheet.
import { flushSync } from "react-dom";
import { openWhenReady, shareTile, useSharedName } from "../lib/sharedTile";
import { QueryClientContext } from "@tanstack/react-query";
import { Suspense, lazy, memo, useContext, useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { Overview, Run } from "../lib/api";
import { money, px, signedMoney } from "../lib/fmt";
import { type HoldingRowData, holdLine, movers } from "../lib/holdrows";
import { type HomeFactsInput, type Say, type StatusFact, type StatusIcon, type StatusTone as Tone, homeFacts, newRunFact, noDecisionFacts } from "../lib/statusrows";
import { ExperimentSheetBody } from "./Experiment";
import { Sheet } from "./Sheet";
import { StockBadge } from "./StockBadge";
import { DayChange } from "./Marks";
import { Tick } from "./Tick";
import type { Freshness } from "../lib/freshness";
import { FreshNote } from "./Fresh";

export type { HoldingRowData } from "../lib/holdrows";
export { allRed } from "../lib/statusrows";

const ICON: Record<StatusIcon | "bars", string> = { warn: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01", cal: "M4 6 H20 V20 H4 Z M4 10.5 H20 M8.5 3 V7 M15.5 3 V7",
  flask: "M9 3 H15 M10 3 V9 L5 18 A2 2 0 0 0 6.8 21 H17.2 A2 2 0 0 0 19 18 L14 9 V3 M7.5 15 H16.5", moon: "M19 14.5 A8 8 0 1 1 9.5 5 A6.5 6.5 0 0 0 19 14.5 Z",
  info: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 11 V16.5 M12 7.5 H12.01", bars: "M6 20 V13 M12 20 V5 M18 20 V9" };
export const StatusChip = ({ icon, tone }: { icon: keyof typeof ICON; tone: Tone }) => <i className={`status-chip ${tone}`} aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24"><path d={ICON[icon]} /></svg></i>;

/** One row of the "What to know" card: the fact in a few words, its colour in the icon only; the explanation opens in a
 *  sheet. */
export function StatusRow({ tone, icon = "warn", head, text, title, children, phoneDup = false }: { tone: Tone; icon?: StatusIcon; /** the row's name; the sheet's title without it */ head?: string; text: ReactNode; title: string; children: ReactNode;
  /** v4 PR 6: the phone halt bar already says this on every page, so on phones the row is not shown a second time. */
  phoneDup?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div role={tone === "breach" ? "alert" : tone === "warn" ? "status" : undefined} className={phoneDup ? "dup-phone" : undefined}>
      <button type="button" className={`status-row ${tone}`} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <StatusChip icon={icon} tone={tone} />
        <span className="status-text"><b>{head ?? title}</b><span className="muted">{text}</span></span>
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg>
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
    <StatusRow tone={f.tone} icon={f.icon} head={f.head} phoneDup={f.dup} title={f.title} text={f.more || f.review ? <>{f.text}{f.more ? ` · ${f.more}` : null}{f.review && <span className="status-review">{f.review}</span>}</> : f.text}>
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

/** The rows of "What to know" (lib/statusrows.ts homeFacts). Never hidden; only their explanations are.
 *  Memoised: a streamed price re-renders Home about once a second and none of these rows depends on it. Of the engine
 *  chip only `asleep` and `note` are read here (its `sub` counts seconds). */
export const HomeStatus = memo(function HomeStatus(p: HomeFactsInput) {
  return <>{homeFacts(p).map((f) => <FactRow key={f.key} f={f} />)}</>;
}, (a, b) => a.run === b.run && a.overview === b.overview && a.risk === b.risk && a.engineLive === b.engineLive && a.book === b.book
  && a.events === b.events && a.engine?.asleep === b.engine?.asleep && a.engine?.note === b.engine?.note && a.engine?.late === b.engine?.late);

/** A skipped decision, late prices or a corporate action, on Home and Safety (lib/statusrows.ts noDecisionFacts). */
export const noDecisionRows = (...a: Parameters<typeof noDecisionFacts>): ReactNode[] => noDecisionFacts(...a).map((f) => <FactRow key={f.key} f={f} />);

/** A fact's explanation, for a page that draws the row itself (Safety). */
export const FactBody = ({ f }: { f: StatusFact }) => <>{f.body.map((b, i) => <Said key={i} b={b} />)}</>;

/** Stakeholder, 16 Nov 2026: an ended run is on screen while a newer run is scheduled (or already running). One row
 *  says so; its sheet can switch to the new run. */
export function NewRunRow({ next, overview, onShow }: { next: Run; overview: Overview; onShow?: () => void }) {
  const f = newRunFact(next, overview);
  return (
    <StatusRow tone="info" icon="info" title={f.title} text={f.text}>
      {f.body.map((b, i) => <Said key={i} b={b} />)}
      {onShow && <button type="button" className="primary sheet-cta" onClick={onShow}>Show the new run</button>}
    </StatusRow>
  );
}

// ---------------------------------------------------------------- top holdings

export function TopHoldings({ rows, max, top = 3, waiting = false, from, fresh, none }: { rows: HoldingRowData[]; max: number | null; top?: number;
  /** what stands in place of an empty list (lib/startover noHoldings, #1971) */ none?: { title: string; line: string };
  /** #604: how fresh the rows' figures are (lib/freshness.ts bookFreshness); nothing shows while they are live */ fresh?: Freshness | null;
  /** The first live prices are on their way: keep the place of each book row's "today" line. */ waiting?: boolean;
  /** Where the book rows' figures come from ("live" or "close"), for Tick: a change of source does not tint. */ from?: string }) {
  const moved = movers(rows, top);
  // the company names are a list of their own (lib/companies.ts), never in the first load; the line keeps its height
  const [names, setNames] = useState<((s: string) => string | null) | null>(null);
  useEffect(() => { let on = true; void import("../lib/companies").then((m) => { if (on) setNames(() => m.shortName); }, () => {}); return () => { on = false; }; }, []);
  return (
    <section aria-labelledby="hold-top-h" className="home-holdings">
      <div className="home-head"><h2 id="hold-top-h">{rows.length ? `Holding ${rows.length}${max ? ` of ${max}` : ""}` : none?.title ?? "Holdings"}</h2>
        <Link to="/positions">{rows.length > top ? `See all ${rows.length} ›` : "Portfolio ›"}</Link></div>
      {rows.length > 0 && <FreshNote f={fresh} what="Holdings" />}
      {rows.length > 0 && moved && <p className="muted hold-sub">Today&apos;s biggest moves</p>}
      {rows.length ? (
        <ul className="hold-rows">
          {(moved ?? rows.slice(0, top)).map((r) => (
            <HoldRow key={r.key} r={r} name={names?.(r.symbol) ?? null} waiting={waiting && !!r.book} from={from} />
          ))}
        </ul>
      ) : none?.line ? <p className="muted" style={{ margin: 0, fontSize: "var(--t-sm)" }}>{none.line}</p> : null}
    </section>
  );
}

/** One holding row. Memoised on its data (plain values, compared as JSON): a streamed price re-renders only the rows
 *  whose figures moved, never the whole list. */
const HoldRow = memo(function HoldRow({ r, name, waiting, from }: { r: HoldingRowData; name: string | null; waiting: boolean; from?: string }) {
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
      <button type="button" className="hold-row" onClick={open}>
        <StockBadge symbol={r.symbol} size={40} vt={tileVt} />
        <span className="hold-mid"><b style={symVt}>{r.symbol}</b>
          <span className="muted">{holdLine(r, name) || "\u00a0"}</span>{r.bar && <PriceBar {...r.bar} />}</span>
        <span className="hold-end num"><b><Tick value={r.value} from={from}>{money(r.value)}</Tick></b>
          {r.gain !== null && <Tick value={r.gain} from={from} className={r.gain > 0 ? "gain" : r.gain < 0 ? "loss" : "flat"}>{signedMoney(r.gain)}</Tick>}
          <DayChange pct={r.day} waiting={waiting} note={r.note} /></span>
      </button>
    </li>
  );
}, (a, b) => JSON.stringify(a) === JSON.stringify(b));

/** Where the price is between the stop and the target; the piece from the price paid to it in the result's colour. */
function PriceBar({ stop, now, target, paid }: { stop: number; now: number; target: number; paid?: number }) {
  const on = (v: number) => Math.max(0, Math.min(1, (v - stop) / (target - stop))) * 100, at = on(now), p = paid === undefined ? at : on(paid);
  return (
    <span className="pbar" role="img" aria-label={`Price ${px(now)} between stop ${px(stop)} and target ${px(target)}`}>
      <s className={at < p ? "down" : undefined} style={{ left: `${Math.min(at, p)}%`, width: `${Math.abs(at - p)}%` }} /><i style={{ left: `${at}%` }} />
    </span>
  );
}
