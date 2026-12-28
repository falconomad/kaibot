import { useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { markPot } from "../lib/potmark";
import { Link } from "react-router-dom";
import { useOnline, useRunCtx } from "../components/Shell";
import { runOver } from "../lib/endline";
import { asOfLine } from "../lib/snapshot";
import { LimitMeters } from "../components/LimitMeters";
import { PotChart } from "../components/PotChart";
import { RANGES, type RangeKey, changePct } from "../lib/chartwords";
import { api } from "../lib/api";
import { LEVELS } from "../lib/model";
import { day, money, signedMoney, tone } from "../lib/fmt";
import { Skeleton } from "../components/Skeleton";
import { PageSkeleton } from "../components/PageSkeleton";
import { Empty, ErrorState } from "../components/States";
import { STALE } from "../lib/poll";
import { Tick } from "../components/Tick";
import { TopHoldings } from "../components/TopHoldings";
import { lazyPage } from "../components/lazyPage";
import { homeView, pctPrecise } from "../lib/homeview";
import { RunBadges } from "../profiles/RunBadges";
import { useBook } from "../components/useBook";
import { heldBook } from "../lib/book";
import { noHoldings, soldSince } from "../lib/startover";
import { useMarks } from "../components/Marks";
import { ExtendedPot, useExtended } from "../components/Extended";
import { SAME_AMOUNT_NOTE, vsSameText, vsSpyText } from "../lib/marks";
import { FreshNote } from "../components/Fresh";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Holding, InOrder, Reserve } from "../components/Reserve";
import { DEST } from "../routes";
import { lagFreshness } from "../lib/ownernotes";

// #378: the market notices are their own chunk (the first load's budget is nearly full); nothing shows until it loads.
// The market notices and the headline line (migration 0043): one chunk of their own, not first load
/** Home's second file: what stands under the chart. Not in the first load, asked for beside the first figures (main.tsx). */
const low = () => import("../components/HomeLow");
const Know = lazyPage(low, (m) => m.Know), Starting = lazyPage(low, (m) => m.Starting), Note = lazyPage(low, (m) => m.DailyNoteCard), LastTrades = lazyPage(low, (m) => m.TradeRows);
export const loadLow = () => Promise.all([Know, Starting, Note, LastTrades].map((x) => x.preload()));
const Lines = lazy(() => import("../components/Lines"));
const News = lazy(() => import("../components/Lines").then((m) => ({ default: m.News })));
/** The headline card's height with its count (components/headlines.css), held above the chart on a first visit. */
const NEWS_BASE_PX = 106;
// N10 (#724): "Since you last looked" is its own chunk with its CSS; nothing shows until it loads
const SinceLastLook = lazy(() => import("../components/SinceLastLook"));

const Chevron = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
);

/** The longest the first figures wait for the book, the line and the engine's record beside them. */
const FIRST_MS = 2_500;

export function Live() {
  const { run, runs, overview, overviewError, retryOverview, meters, risk, pickRun, link, asOf: stored, filling } = useRunCtx();
  const online = useOnline();
  // P7-1 / S7-5 (#1632, #1645): the pot, the chart and the holdings come from the overview, the book and the pot line;
  // the 500 trade rows are only for a replay's "Trades on <last day>" card, so a paper run never asks for them and
  // nothing on Home waits for them (the card has its own skeleton).
  const trades = useQuery({ queryKey: ["trades-all", run.id], queryFn: () => api.trades(run.id, 500, 0), enabled: run.kind === "replay" });
  // S48: chapter boundaries on the pot chart. Optional: if the RPC isn't there yet, the chart simply has no markers.
  const chapters = useQuery({ queryKey: ["chapters", run.id], queryFn: () => api.chapters(run.id), enabled: run.kind === "paper", staleTime: STALE.daily, retry: false });
  // #130: the pot line marked to market (kb_equity_series) once the ledger has closes; before that, realised results.
  const { series, book: bookQ } = useBook(run);
  // P7-2 (#1633): while the shell shows the last visit's figures, the book and the line are the stored ones (with their
  // time on screen) until the live answers land; never mixed with live prices.
  // The overview may land before the book: the stored book and line stay, under their time, until theirs are here too
  // (owner, 24 Dec 2026: the holdings went away and came back).
  const last = useRef(stored);
  if (stored) last.current = stored;
  const lines = bookQ.isLoading || series.isLoading;
  const asOf = stored ?? (lines ? last.current : null);
  const useBookData = heldBook(bookQ.data ?? asOf?.book ?? undefined, overview?.ledger);
  const seriesData = series.data ?? asOf?.series ?? undefined;
  // Stakeholder, 19 Nov 2026: between two closes the book is marked at the paper account's prices (lib/marks.ts),
  // asked for every 10 s while the market is open. The book itself keeps its 5-minute cache.
  const mk = useMarks(run, overview);
  const marksNow = asOf ? null : mk.marks;
  /** Live prices are about to replace the figures: the places that only they fill are kept. */
  const soon = mk.waiting || (!!asOf && !!mk.marks);
  // #1070: outside the regular session, the latest extended-hours prices, on their own line (never the pot itself)
  const ext = useExtended(run, useBookData);
  const lv = run.level ? LEVELS[run.level] : null;
  const [rangePick, setRange] = useState<RangeKey>("ALL");
  // #311: the daily note's event comes with kb_health's events. Home does not fetch them for it (the first load stays
  // lean); it reads them when Engine or Activity already did, and the heartbeat's copy otherwise.
  const healthCache = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: false });
  // #604: the market calendar for the "Next" line, from the market notices' answer when that chunk has fetched it
  // (kb_market_notices `sessions`); never asked for here.
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: () => import("../lib/notices").then((m) => m.fetchNotices()), enabled: false });
  const [first, setFirst] = useState(true);
  useEffect(() => { const t = setTimeout(() => setFirst(false), FIRST_MS); return () => clearTimeout(t); }, []);
  // P7-19 (#1678): when the pot is on the screen with the server's figures (lib/vitals keeps it on this device)
  const wait = !overview || (first && !asOf && filling !== undefined && (filling || lines));
  useEffect(() => { if (!wait && !asOf) markPot(); }, [wait, asOf]);
  if (overviewError) return <ErrorState what="The run overview" error={overviewError} retry={retryOverview} />;
  // The book and the pot line are asked for beside the overview (lib/startup.ts), so they normally land with it.
  // Asked at the same moment, so the page is drawn once, whole; what is later than FIRST_MS comes in on its own.
  if (wait) return <PageSkeleton page="home" delay={0} />; // D7-10 (#1669)

  const v = homeView({ run, runs: runs ?? [], overview, book: useBookData, series: seriesData, marks: marksNow, events: healthCache.data?.events, calendar: calendar.data?.sessions,
    link, stored: !!asOf, range: rangePick, watching: mk.watching, pricesAt: mk.pricesAt });
  const { daily, live, end, spyAt, ranges, range, shown, shownBelow, sameAll, chip, pot, vsSpy, spyPct, vsSame, samePct, ended, newer, book, rows, note, runRule, endL, allTime, src, potFresh, rowsFresh, newsFresh,
    next, chartStart, rangeChange, caption } = v;
  const beat = overview.heartbeat.find((h) => h.process === "engine");
  const lastDay = [...daily].reverse().find((d) => d.trades > 0);
  const lastRows = lastDay && trades.data ? trades.data.rows.filter((t) => t.entry_ts.slice(0, 10) === lastDay.session) : [];
  const red = risk?.severity === "breach" ? risk.items[0] : null; // while that file is on its way, or missing, a halt still stands here

  return (
    <>
      {/* #738: each card has its own error boundary, so one broken card leaves the others on the page */}
      <ErrorBoundary name="Pot">
      <div className="home-band">
        <section aria-labelledby="pot-h" className="home-hero">
          <div className="home-top"><h1 id="pot-h" className="home-label">{run.kind === "replay" ? "Pot at the end of the replay" : newer?.status === "scheduled" ? "Last run (ended)"
            : ended ? "Paper pot · run ended" : "Paper pot"}</h1>
            {/* P7-2 (#1633): stored figures always carry their time, and say they are being replaced: beside the name, so
                nothing moves when the line goes */}
            {asOf && <span className="muted num home-asof" role="status">{asOfLine(asOf.at, online)}</span>}</div>
          {/* `from`: a change of source (live prices, the engine's row, a close) is not a move of the market: no tint */}
          <div className="hero num"><Tick value={pot} from={src}>{money(pot)}</Tick></div>
          <div className="num home-change">
            {/* S7-16 (#1653): each change in dollars and per cent; with a range chosen on the chart, the second figure is
                that range's change, so the buttons show a result and not only another line */}
            <Tick value={allTime} from={src} className={tone(allTime)}>{signedMoney(allTime)} all time <span className="home-pct">({changePct(pot, run.amount_usd) || "0.0%"})</span></Tick>
            {rangeChange ? <span className={`home-range ${tone(rangeChange.usd)}`} role="status">{signedMoney(rangeChange.usd)} {rangeChange.words} <span className="home-pct">({rangeChange.pct})</span></span>
              : soon ? <span className="sk home-day" aria-hidden="true" /> : live && live.dayPnl !== null && <Tick value={live.dayPnl} from={src} className={tone(live.dayPnl)}>{signedMoney(live.dayPnl)} {live.dayLabel} <span className="home-pct">({pctPrecise(live.dayPct ?? 0)})</span></Tick>}
            {/* #1332 c: the first screen keeps the same amount in SPY; the raw S&P 500 lead (fully invested) is in Details.
                Only a line without the invested share (before the ledger sent it) still says the S&P 500 lead here. */}
            {vsSame === null && <span className="muted desk-only">{vsSpyText(vsSpy, spyAt, true, end?.spyGap)}</span>}
            {/* W-4 (third audit, #882): the honest comparison is shown at every width, phones included; the fully invested
                one above stays desktop only (the chart's legend has it, with the invested and cash line under it) */}
            {vsSame !== null && <span className="muted home-same" title={SAME_AMOUNT_NOTE}>{vsSameText(vsSame, spyAt, true, end?.spyGap)}</span>}
          </div>
          <Reserve id="pot" waiting={!!asOf || soon || healthCache.isLoading || (ext.state === "hidden" && !!ext.waiting)}>
          <RunBadges run={run} />
          <FreshNote f={potFresh} what="Pot" />
          {run.kind === "paper" && !ended && <ExtendedPot v={ext} waiting={!!asOf} />}
          {/* N7 (#724): the engine's record is ahead of what the database gave this screen */}
          {run.kind === "paper" && !ended && <FreshNote f={lagFreshness(beat?.detail)} what="Figures" />}
          {next && <Link to={DEST.rule} className="home-next" title={next.text}><svg width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6 H20 V20 H4 Z M4 10 H20 M8 3 V7 M16 3 V7" /></svg><span><span className="next-full">{next.text}</span><span className="next-short" aria-hidden="true">{next.short}</span></span><Chevron /></Link>}
          </Reserve>
        </section>
        {/* owner, 23 Dec 2026: the news at the top, beside the pot under its limit from 1,100 px, under the pot below that. A
            halt or a red limit is above it, in the shell's red bar; the pot and today's change stay first (M-5). Its space is
            held, so the chart below does not move. */}
        <div className="home-side">
        {/* R4-APP-7: a run that is over is held to no limit: no meter */}
        {meters?.limits && run.kind === "paper" && !ended && (
          <div className="desk-only meters home-meters" aria-label="Limits">
            <LimitMeters meters={meters} />
          </div>
        )}
        {!meters && run.kind === "paper" && !ended && <span className="desk-only sk meters-wait" aria-hidden="true" />}
        {run.kind === "paper" && !ended && <Reserve id="news" base={NEWS_BASE_PX}><Suspense fallback={<Holding />}><News viewer="owner" fresh={newsFresh} /></Suspense></Reserve>}
        </div>
      </div>
      </ErrorBoundary>

      {/* #1332 e: from 1,100 px the chart and the day's movers sit side by side (app.css .home-cols); one column below */}
      <div className="home-cols">
      <ErrorBoundary name="Pot chart">
      <section aria-label="Pot over time" className="home-chart">
        <PotChart data={shown} start={chartStart} compact caption={run.kind === "paper" ? caption ?? "" : null} quiet={!!live?.live} benchmark={sameAll ? "same" : "spy"}
          views peaks={shownBelow} endLine={endL?.pct ?? null}
          base={range === "ALL" || !shown.length ? { pot: run.amount_usd, spy: run.amount_usd, same: run.amount_usd }
            : { pot: shown[0].pot, spy: shown[0].spy, ...(shown[0].spyMatched !== undefined ? { same: shown[0].spyMatched } : {}) }}
          markers={(chapters.data ?? []).filter((c) => c.version > 0 && c.from).map((c) => ({ session: c.from.slice(0, 10), label: "Changed" }))}
          controls={ranges.length > 1 && <div className="range" role="group" aria-label="Chart range">
          {RANGES.filter(([k]) => ranges.includes(k)).map(([k, , label]) => <button key={k} type="button" aria-pressed={range === k} onClick={() => setRange(k)}>{label}</button>)}
          {/* S7-16: beside the buttons too, where the finger is (on a phone the pot's lines are above the screen by now) */}
          {rangeChange && <span className={`range-result num ${tone(rangeChange.usd)}`} aria-hidden="true">{signedMoney(rangeChange.usd)} ({rangeChange.pct})</span>}
        </div>} />
      </section>
      </ErrorBoundary>

      {run.kind === "paper" && <ErrorBoundary name="Holdings"><TopHoldings none={noHoldings(book, bookQ.isError, !ended && !runOver(overview, run.id))} more={book?.now?.bought.length} note={soldSince(book)} fresh={rowsFresh} from={live?.live ? "live" : live?.engine ? "engine" : "close"} rows={rows} max={book?.positions.length ? null : lv?.maxPositions ?? null} waiting={soon} loading={!book && !bookQ.isError} /></ErrorBoundary>}
      </div>
      {/* S7-15 (#1652, audit 7): on the first phone screen the pot, its change and the chart; the notices come after the
          chart and the day's movers, where a late card (S7-17: the earnings card, layout shift 0.13) moves nothing in view.
          A halt or a red limit still shows at once in the shell's red bar and the header chip.
          M-5 (audit 4, #1232): the pot and today's change come first, under the shell's red bar; the notices follow it,
          one line each (their sheets say the rest), and the earnings card is never above the pot. At 320x568 with a
          halt, "No decision today", the experiment and the earnings card the pot had moved under the tab bar. */}
      <div className="home-notices">
      {/* the rows, the details and the note are in Home's second file (components/HomeLow): they stand under the chart */}
      <InOrder parts={[
      <ErrorBoundary name="What to know"><Suspense fallback={red ? <p className="banner warn" role="alert">{red} <Link to="/safety">Safety</Link></p> : <Holding />}>
        <Know waiting={!!asOf || (healthCache.isLoading && !red)} {...{ run, overview, risk, meters: ended ? undefined : meters, ended, chip, book, events: healthCache.data?.events, newer, onShow: newer && pickRun ? () => pickRun(newer.id) : undefined,
          spyAt, spyPct, spyGap: end?.spyGap, vsSpy, vsSame, samePct, capPct: runRule?.capPct ?? null, endPct: endL?.pct ?? null }} />
      </Suspense></ErrorBoundary>,
      run.kind === "paper" && !ended && (
        <ErrorBoundary name="Since you last looked" compact><Suspense fallback={<Holding />}><SinceLastLook run={run} /></Suspense></ErrorBoundary>
      ),
      <Suspense fallback={<Holding />}><Starting run={run} overview={overview} unseen={!!(chip.lost || chip.checking)} /></Suspense>,
      run.kind === "paper" && <Suspense fallback={<Holding />}><Lines viewer="owner" earnings={!ended} held={book ? [...book.positions, ...book.now?.bought ?? []].map((p) => p.symbol) : undefined} /></Suspense>,
      note && <Suspense fallback={<Holding />}><Note note={note} /></Suspense>,
      ]} />
      </div>

      {run.kind === "replay" && (
        <section className="card" aria-labelledby="last-h">
          <h2 id="last-h">{lastDay ? `Trades on ${day(lastDay.session)}, the last trading day` : "Trades"}</h2>
          {trades.isError ? <ErrorState what="Trades" error={trades.error} retry={() => trades.refetch()} />
            : trades.isPending ? <Skeleton variant="list" />
            : lastRows.length ? <Suspense fallback={null}><LastTrades rows={lastRows} /></Suspense> : <Empty>No trades yet.</Empty>}
        </section>
      )}
    </>
  );
}
