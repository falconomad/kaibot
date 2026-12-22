import { SPY_PRICE_ONLY } from "../lib/spydividend";
import { serverNow } from "../lib/serverclock";
import { skipToken, useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useEffect, useState } from "react";
import { markPot } from "../lib/potmark";
import { Link, useNavigate } from "react-router-dom";
import { engineChip, useOnline, useRunCtx } from "../components/Shell";
import { asOfLine } from "../lib/snapshot";
import { LimitMeters } from "../components/LimitMeters";
import { PotChart } from "../components/PotChart";
import { RANGES, type RangeKey, changePct, chartCaption, rangesFor } from "../lib/chartwords";
import { api, type Level, type Trade } from "../lib/api";
import { LEVELS, curve, stats } from "../lib/model";
import { clock, dateEt, day, money, pct, px, R, signedMoney, timeBoth, tone, shares } from "../lib/fmt";
import { exitText, ruleName } from "../lib/explain";
import { etToday } from "../lib/derive";
import { StockCell } from "../components/StockBadge";
import { Skeleton } from "../components/Skeleton";
import { PageSkeleton } from "../components/PageSkeleton";
import { Empty, ErrorState } from "../components/States";
import { STALE } from "../lib/poll";
import { RuleExperiment } from "../components/Experiment";
import { Tick } from "../components/Tick";
import { HomeStatus, NewRunRow, StatusChip, TopHoldings } from "../components/StatusRows";
import { holdingRows } from "../lib/holdrows";
import { type StartState, startState } from "../lib/startstate";
import { RunBadges } from "../profiles/RunBadges";
import { useBook } from "../components/useBook";
import { mtmCurve } from "../lib/book";
import { noHoldings } from "../lib/startover";
import { DailyNoteCard } from "../components/DailyNote";
import { engineDetail } from "../components/Experiment";
import { dailyNote, showNote } from "../lib/engineevents";
import { experimentsFrom, multiDayFrom } from "../lib/experiment";
import { useMarks } from "../components/Marks";
import { ExtendedPot, useExtended } from "../components/Extended";
import { SAME_AMOUNT_NOTE, homeLine, investedShare, potLive, vsSameText, vsSpyText } from "../lib/marks";
import { FreshNote } from "../components/Fresh";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Reserve } from "../components/Reserve";
import { bookFreshness, holdingsFreshness, newsFreshness } from "../lib/freshness";
import { nextAction } from "../lib/nextaction";
import { NAME } from "../brand/brand";
import { DEST } from "../routes";
import { PRICE_SOURCE, lagFreshness } from "../lib/ownernotes";
import { runEnd } from "../lib/endline";

// #378: the market notices are their own chunk (the first load's budget is nearly full); nothing shows until it loads.
// The market notices and the headline line (migration 0043): one chunk of their own, not first load
const Lines = lazy(() => import("../components/Lines"));
/** What Home holds for the late lines on a first visit: the upcoming-earnings card with its title, its line and its
 *  source (components/UpcomingEarnings.tsx), measured: 139 px under 360 px (its line takes three lines), 117 px from 360
 *  to 430 px, 94 px wider. More than the card is a gap under it on that one visit; less would move the page. */
export const earningsBasePx = (width: number) => (width < 360 ? 139 : 117);
// #1332 a: Home no longer holds that space on a first visit: the card shows only when it has a date (most days it has
// none), so a held block was a blank 140 px above the pot. Reserve keeps the late lines' height from the last visit.
// N10 (#724): "Since you last looked" is its own chunk with its CSS; nothing shows until it loads
const SinceLastLook = lazy(() => import("../components/SinceLastLook"));

export function TradeRows({ rows }: { rows: Trade[] }) {
  const nav = useNavigate();
  const beats = useRunCtx()?.overview?.heartbeat;
  return (
    <table className="list" tabIndex={0} aria-label="Trades">
      <thead><tr><th>Stock</th><th>Time (ET)</th><th className="hide-sm">Why it closed</th><th className="r hide-sm">Entry → exit</th><th className="r">P&amp;L</th><th className="r">R</th><th className="hide-sm">Room</th></tr></thead>
      <tbody>
        {rows.map((t) => (
          <tr key={t.id} className="click" tabIndex={0} aria-label={`${t.symbol} trade on ${dateEt(t.entry_ts)}: open details`}
            onClick={() => nav(`/positions/${t.id}`)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); nav(`/positions/${t.id}`); } }}>
            <td title={`code: ${t.strategy}`}><StockCell symbol={t.symbol} sub={`${shares(t.qty)} · ${ruleName(t.strategy)}`} />
              <RuleExperiment code={t.strategy} beats={beats} /></td>
            <td className="num muted">{dateEt(t.entry_ts)} {clock(t.entry_ts)}</td>
            <td className="muted hide-sm" title={t.exit_reason ? `code: ${t.exit_reason}` : undefined}>{exitText(t.exit_reason)}</td>
            <td className="r num hide-sm">{px(t.entry_px)} → {t.exit_px === null ? "open" : px(t.exit_px)}</td>
            <td className={`r num ${tone(t.pnl_usd)}`}>{signedMoney(t.pnl_usd)}</td>
            <td className="r num">{R(t.pnl_usd, t.risk_usd)}</td>
            <td className="hide-sm">{t.verdict && <span className={`tag ${t.verdict}`}>{t.verdict}</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A new run between "Start paper run" and its first session: the true state, never "waits for the engine" while the
 *  engine's heartbeat is fresh. */
export function StartBanner({ state: s }: { state: StartState }) {
  if (s.kind === "none") return null;
  const what = s.kind !== "scheduled" && s.amount !== null
    ? <><b className="num">{money(s.amount)}</b>{s.level && LEVELS[s.level as Level] ? <> at <b>{LEVELS[s.level as Level].name}</b></> : null}</> : null;
  if (s.kind === "queued_waiting") return (
    <div className="banner warn" role="status">A new run{what ? <> of {what}</> : null} is queued. It waits for the engine: its last heartbeat is more than
      90 seconds old.</div>
  );
  if (s.kind === "queued_selling") return (
    <div className="banner" role="status">A new run{what ? <> of {what}</> : null} is waiting: the old run's sale is not complete yet, buys are blocked.</div>
  );
  if (s.kind === "queued_online") return (
    <div className="banner" role="status">A new run{what ? <> of {what}</> : null} is queued. The engine is online and picks it up within about 10 seconds.</div>
  );
  const when = s.marketOpen ? "the market is open, so it starts within a minute or two"
    : s.nextOpen ? `starts at the next open, ${dateEt(s.nextOpen)}, ${timeBoth(s.nextOpen)}` : "starts at the next open";
  return (
    <div className="banner" role="status">
      <b>The engine has accepted it.</b> {s.online ? <>Scheduled: {when}.</>
        : <>Scheduled: it starts at the next open, if the engine is running then (its last heartbeat is more than 90 seconds old).</>}
    </div>
  );
}



const Chevron = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
);

/** S7-16 (#1653): the words after a range's change ("+$412.10 (+0.43%) past week"). */
const RANGE_WORDS: Record<Exclude<RangeKey, "ALL">, string> = { "1W": "past week", "1M": "past month", "3M": "past 3 months" };
/** A day's change in per cent as `changePct` writes it: a tiny move is not "0.00%". */
const pctPrecise = (p: number) => changePct(100 + p, 100) || "0.0%";

export function Live() {
  const { run, runs, overview, overviewError, retryOverview, meters, risk, pickRun, link, asOf } = useRunCtx();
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
  const useBookData = bookQ.data ?? asOf?.book ?? undefined;
  const seriesData = series.data ?? asOf?.series ?? undefined;
  // Stakeholder, 19 Nov 2026: between two closes the book is marked at the paper account's prices (lib/marks.ts),
  // asked for every 10 s while the market is open. The book itself keeps its 5-minute cache.
  const mk = useMarks(run, overview);
  const marksNow = asOf ? null : mk.marks;
  // #1070: outside the regular session, the latest extended-hours prices, on their own line (never the pot itself)
  const ext = useExtended(run, useBookData);
  const lv = run.level ? LEVELS[run.level] : null;
  const [rangePick, setRange] = useState<RangeKey>("ALL");
  // #311: the daily note's event comes with kb_health's events. Home does not fetch them for it (the first load stays
  // lean); it reads them when Engine or Activity already did, and the heartbeat's copy otherwise.
  const healthCache = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: false });
  // #604: the market calendar for the "Next" line, from the market notices' answer when that chunk has fetched it
  // (kb_market_notices `sessions`); never asked for here.
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: skipToken });
  // P7-19 (#1678): when the pot is on the screen with the server's figures (lib/vitals keeps it on this device)
  useEffect(() => { if (overview && !asOf) markPot(); }, [overview, asOf]);
  if (overviewError) return <ErrorState what="The run overview" error={overviewError} retry={retryOverview} />;
  // The book and the pot line are asked for beside the overview (lib/startup.ts), so they normally land with it.
  if (!overview) return <PageSkeleton page="home" />; // D7-10 (#1669)

  const daily = overview.daily;
  const marked = (seriesData ?? []).filter((p) => p.marked);
  const closes = marked.length ? mtmCurve(run.amount_usd, seriesData!, daily) : curve(run.amount_usd, daily);
  // Product, 16 Nov 2026: the line ends at the hero figure. Stakeholder, 18 Nov 2026: the hero and the line are the
  // marked book (kb_book close_equity, the same series), never the sum of closed trades. 19 Nov 2026: live prices when
  // the account holds exactly the book, else the engine's minute ledger (potLive); the earlier points stay the booked
  // closes. 24 Nov 2026: the hero, "Ahead of / Behind the S&P 500" and the chart's legend all read ONE last point
  // (lib/marks.homeLine). While the pot is live it is today's point, and its S&P 500 value moves with SPY now (the
  // last close's SPY value x SPY now / SPY's previous close, from the same /api/marks answer, at most 30 s old). With no
  // fresh SPY price it holds the last close, as before, and the text says "at last close": never a silent mix.
  const liveNow = run.kind === "paper" ? potLive(run, overview, useBookData, seriesData, marksNow) : null;
  const { curve: c, end, spyAt } = homeLine(closes, liveNow, marksNow?.spy, etToday(), run.amount_usd);
  // Stakeholder, 19 Nov 2026: with few sessions every range drew the same line; only ranges that show less than All
  const ranges = rangesFor(c.length);
  const range = ranges.includes(rangePick) ? rangePick : "ALL";
  const keep = RANGES.find((r) => r[0] === range)![1];
  // #1331 (charts_v1 section 2): how far each close is under the run's running peak (from the run's start, whatever the
  // range), for the chart's Below peak view; and the dotted line is the same amount in SPY when every point carries it
  // (owner's choice 1A, the fair comparison), SPY fully invested otherwise.
  let peakSoFar = run.amount_usd;
  const below = c.map((p) => { peakSoFar = Math.max(peakSoFar, p.pot); return peakSoFar > 0 ? Math.max(0, (1 - p.pot / peakSoFar) * 100) : 0; });
  const sameAll = c.length > 0 && c.every((p) => p.spyMatched !== undefined);
  const shown = keep && c.length > keep ? c.slice(-keep - 1) : c;
  const shownBelow = keep && below.length > keep ? below.slice(-keep - 1) : below;
  // only the curve's figures (net and SPY) are read here; they come from the daily rows, not from trades
  const s = stats(run.amount_usd, daily, []);
  const live = liveNow;
  const chip = engineChip(overview, run, healthCache.data?.events, serverNow(), link); // M-2 (#1279)
  const pot = end?.pot ?? live?.pot ?? run.amount_usd;
  const lastDay = [...daily].reverse().find((d) => d.trades > 0);
  const lastRows = lastDay && trades.data ? trades.data.rows.filter((t) => t.entry_ts.slice(0, 10) === lastDay.session) : [];
  // the pot's gain (marked) against SPY's from the same start, both read from the line's last point
  const vsSpy = (live ? pot - run.amount_usd : s.netUsd) - (end ? end.spy - run.amount_usd : 0);
  const spyPct = end ? ((end.spy - run.amount_usd) / run.amount_usd) * 100 : s.spyPct;
  // #719 (audit 2 8.1): the same gap against SPY held at the pot's own invested share each day, read from the same
  // point; only when the line carries it (the marked series with its exposure). The line above stays as it is.
  const same = end?.spyMatched;
  const vsSame = same !== undefined ? (live ? pot - run.amount_usd : s.netUsd) - (same - run.amount_usd) : null;
  const samePct = same !== undefined ? ((same - run.amount_usd) / run.amount_usd) * 100 : null;
  // Stakeholder, 16 Nov 2026: while a newer run is scheduled, an ended run's pot must not read as the current one.
  const ended = run.kind === "paper" && !["scheduled", "running", "paused"].includes(run.status);
  const newer = ended ? (runs ?? []).filter((r) => r.kind === "paper" && r.id !== run.id && r.created_at >= run.created_at
    && ["scheduled", "running", "paused"].includes(r.status)).sort((a, b) => b.created_at.localeCompare(a.created_at))[0] ?? null : null;

  const book = useBookData;
  const rows = holdingRows(live?.positions ?? {}, book, live?.live ?? live?.engine);
  const noteNow = run.kind === "paper" && !ended
    ? dailyNote(multiDayFrom(engineDetail(overview.heartbeat)), (healthCache.data?.events ?? []).filter((e) => e.run_id === null || e.run_id === run.id)) : null;
  const note = noteNow && showNote(noteNow) ? noteNow : null;
  // W-8 (#885): the running rule's own limits (the heartbeat's experiment row at the run's level), not the day rules'
  const runExps = experimentsFrom(engineDetail(overview.heartbeat));
  const runRule = runExps.find((e) => e.level === run.level) ?? runExps[0] ?? null;
  const endL = runEnd(overview, run); // S7-10 (#1650): the one end line (lib/endline)
  const allTime = pot - run.amount_usd;
  const src = live?.fresh?.kind ?? "none";
  // #604: one freshness rule for the pot, the holdings and the headlines (lib/freshness.ts); words only when not live
  const potFresh = run.kind === "paper" && !ended && !asOf ? bookFreshness(live?.fresh, mk.watching, mk.pricesAt) : null;
  const rowsFresh = run.kind === "paper" && !ended && !asOf ? holdingsFreshness(live, book?.session, mk.watching, mk.pricesAt) : null;
  const beat = overview.heartbeat.find((h) => h.process === "engine");
  const newsFresh = newsFreshness(beat?.detail, !chip.asleep);
  const next = nextAction({ run, detail: beat?.detail, engine: chip, held: book?.positions.length ?? 0,
    events: (healthCache.data?.events ?? []).filter((e) => e.run_id === null || e.run_id === run.id), calendar: calendar.data?.sessions });
  const chartStart = range === "ALL" ? run.amount_usd : shown[0]?.pot ?? run.amount_usd;
  // S7-16: the chosen range's change, from the first point the chart shows to the pot now
  const rangeChange = range !== "ALL" && shown.length ? { usd: pot - chartStart, pct: changePct(pot, chartStart) || "0.0%", words: RANGE_WORDS[range] } : null;
  // W-4 (third audit): under the legend at every width, how much of the pot is in stocks and how much is cash (the SPY
  // line beside it is fully invested). The share of the pot on screen, from the same source as the pot (lib/marks.ts);
  // "at the last close" only when the pot is today's and the share could only be read from the last booked close.
  const inv = run.kind === "paper" ? investedShare(book, live, overview) : null;
  const caption = run.kind === "paper" ? chartCaption(c.filter((p) => !p.live).length, inv?.share ?? null,
    inv?.at === "close" && src !== "close" && src !== "none", sameAll) : null;

  return (
    <>
      {/* #738: each card has its own error boundary, so one broken card leaves the others on the page */}
      <ErrorBoundary name="Pot">
      <div className="home-band">
        <section aria-labelledby="pot-h" className="home-hero">
          <h1 id="pot-h" className="home-label">{run.kind === "replay" ? "Pot at the end of the replay" : newer?.status === "scheduled" ? "Last run (ended)"
            : ended ? "Paper pot · run ended" : "Paper pot"}</h1>
          {/* `from`: a change of source (live prices, the engine's row, a close) is not a move of the market: no tint */}
          <div className="hero num"><Tick value={pot} from={src}>{money(pot)}</Tick></div>
          <div className="num home-change">
            {/* S7-16 (#1653): each change in dollars and per cent; with a range chosen on the chart, the second figure is
                that range's change, so the buttons show a result and not only another line */}
            <Tick value={allTime} from={src} className={tone(allTime)}>{signedMoney(allTime)} all time <span className="home-pct">({changePct(pot, run.amount_usd) || "0.0%"})</span></Tick>
            {rangeChange ? <span className={`home-range ${tone(rangeChange.usd)}`} role="status">{signedMoney(rangeChange.usd)} {rangeChange.words} <span className="home-pct">({rangeChange.pct})</span></span>
              : live && <Tick value={live.dayPnl} from={src} className={tone(live.dayPnl)}>{signedMoney(live.dayPnl)} {live.dayLabel} <span className="home-pct">({pctPrecise(live.dayPct)})</span></Tick>}
            {/* #1332 c: the first screen keeps the same amount in SPY; the raw S&P 500 lead (fully invested) is in Details.
                Only a line without the invested share (before the ledger sent it) still says the S&P 500 lead here. */}
            {vsSame === null && <span className="muted desk-only">{vsSpyText(vsSpy, spyAt, true, end?.spyGap)}</span>}
            {/* W-4 (third audit, #882): the honest comparison is shown at every width, phones included; the fully invested
                one above stays desktop only (the chart's legend has it, with the invested and cash line under it) */}
            {vsSame !== null && <span className="muted home-same" title={SAME_AMOUNT_NOTE}>{vsSameText(vsSame, spyAt, true, end?.spyGap)}</span>}
          </div>
          <RunBadges run={run} />
          <FreshNote f={potFresh} what="Pot" />
          {/* P7-2 (#1633): stored figures always carry their time, and say they are being replaced */}
          {asOf && <p className="muted num home-asof" role="status">{asOfLine(asOf.at, online)}</p>}
          {run.kind === "paper" && !ended && !asOf && <ExtendedPot v={ext} />}
          {/* N7 (#724): the engine's record is ahead of what the database gave this screen */}
          {run.kind === "paper" && !ended && <FreshNote f={lagFreshness(beat?.detail)} what="Figures" />}
          {next && <Link to={DEST.rule} className="home-next"><svg width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6 H20 V20 H4 Z M4 10 H20 M8 3 V7 M16 3 V7" /></svg><span>{next}</span><Chevron /></Link>}
        </section>
        {meters?.limits && run.kind === "paper" && (
          <div className="desk-only meters home-meters" aria-label="Limits">
            <LimitMeters meters={meters} />
          </div>
        )}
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

      {run.kind === "paper" && <ErrorBoundary name="Holdings"><TopHoldings none={noHoldings(book, bookQ.isError, !ended)} fresh={rowsFresh} from={live?.live ? "live" : live?.engine ? "engine" : "close"} rows={rows} max={book?.positions.length ? null : lv?.maxPositions ?? null} waiting={mk.waiting} /></ErrorBoundary>}
      </div>
      {/* S7-15 (#1652, audit 7): on the first phone screen the pot, its change and the chart; the notices come after the
          chart and the day's movers, where a late card (S7-17: the earnings card, layout shift 0.13) moves nothing in view.
          A halt or a red limit still shows at once in the shell's red bar and the header chip.
          M-5 (audit 4, #1232): the pot and today's change come first, under the shell's red bar; the notices follow it,
          one line each (their sheets say the rest), and the earnings card is never above the pot. At 320x568 with a
          halt, "No decision today", the experiment and the earnings card the pot had moved under the tab bar. */}
      <div className="home-notices">
      <section className="home-know" aria-labelledby="know-h">
        <div className="home-head"><h2 id="know-h">What to know</h2></div>
        <div className="status-rows">
          {newer && <NewRunRow next={newer} overview={overview} onShow={pickRun ? () => pickRun(newer.id) : undefined} />}
          <HomeStatus run={run} overview={overview} risk={risk} engineLive={chip.live} engine={chip} book={book} events={healthCache.data?.events} />
          <details className="home-details">
            <summary className="status-row"><StatusChip icon="bars" tone="info" /><span className="status-text"><b>Details</b><span className="muted">Against the S&amp;P 500, real money, the rule</span></span><Chevron /></summary>
            <div className="home-details-body">
              <div className="kv">
                <span title={SPY_PRICE_ONLY}>S&amp;P 500 (SPY) price, same start{spyAt === "close" ? " (last close)" : ""}</span><span /><span className="v num">{pct(spyPct)}</span>
                <span>{vsSpyText(vsSpy, spyAt, false, end?.spyGap)}</span><span /><span className="v num">{money(Math.abs(vsSpy))}</span>
                {vsSame !== null && samePct !== null && <>
                  <span title={SAME_AMOUNT_NOTE}>The same amount in SPY (at the pot&apos;s invested share){spyAt === "close" ? " (last close)" : ""}</span><span /><span className="v num">{pct(samePct)}</span>
                  <span>{vsSameText(vsSame, spyAt, false, end?.spyGap)}</span><span /><span className="v num">{money(Math.abs(vsSame))}</span>
                </>}
              </div>
              {vsSame !== null && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: "var(--sp-2) 0 0" }}>The same amount in SPY: {SAME_AMOUNT_NOTE.split(": ")[0]}.</p>}
              {meters?.limits && run.kind === "paper" && (
                <div className="phone-only meters meters-home" aria-label="Limits">
                  <LimitMeters meters={meters} />
                </div>
              )}
              {/* Third audit, W-8 (#885): the old "Evidence toward the go-live bar" counted the retired day rules' trades against
                  900, 3 months and t 3, and "Rules for <level>" listed the day rules' risk per trade and daily stop. The rule
                  that trades books no trade rows, so those figures never moved. The verdict is the engine's (Go / no-go), and
                  the limits shown are the running rule's own, from the heartbeat. */}
              <section aria-labelledby="bar-h">
                <h3 id="bar-h">Good enough for real money?</h3>
                {/* W4-06 (audit 4, #1220): the true state. The gate counts closed trades on the current code; the rule that trades
                    books none and the count starts again at each release, so the gate cannot judge it. */}
                <p style={{ fontSize: "var(--t-sm)", margin: 0 }}>No rule trades real money unless it passes its pass mark. The test counts closed
                  trades on the current version; the rule that trades now books none, so it can neither pass nor fail there, and real money
                  stays barred for it. Its paper run is judged by how closely it tracks its replay instead. Details: <Link to="/rule#evidence">Rule › Evidence</Link>.</p>
              </section>
              {run.kind === "paper" && <p className="muted price-source" style={{ fontSize: "var(--t-sm)", margin: 0 }}>{PRICE_SOURCE}</p>}
              {/* Third audit, W-19 (#887): the pot is not the broker's account total */}
              {run.kind === "paper" && <p className="muted pot-inside" style={{ fontSize: "var(--t-sm)", margin: 0 }}>The pot is the {money(run.amount_usd).replace(/\.00$/, "")} this run
                started with, and what became of it. It sits inside a larger paper account at the broker, so the broker&apos;s own total is higher.</p>}
              <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Reported P&amp;L is the worse of broker fills and the stricter cost model.
                {run.kind === "paper" && <> Pause buying or sell everything on <Link to="/safety">Safety</Link>.</>}</p>
              {/* #1332 d: the rule's limits live on the Rule page; the two places a new reader needs are rows, not links in text */}
              <ul className="rows home-detail-rows">
                <li><Link to={DEST.rule} className="row"><span className="row-mid"><b>Rule and its limits</b><span className="muted">
                  {[runRule?.capPct != null ? `up to ${runRule.capPct}% invested` : null,
                    endL ? `ends at ${Number(endL.pct.toFixed(1))}% below its peak` : null].filter(Boolean).join(" · ")
                    || `what ${NAME} follows, and what you can change`}</span></span><Chevron /></Link></li>
                <li><Link to="/how" className="row"><span className="row-mid"><b>How {NAME} decides</b><span className="muted">Seven steps, in plain words</span></span><Chevron /></Link></li>
              </ul>
            </div>
          </details>
        </div>
      </section>
      {run.kind === "paper" && !ended && (
        <Reserve id="since"><ErrorBoundary name="Since you last looked" compact><Suspense fallback={null}><SinceLastLook run={run} /></Suspense></ErrorBoundary></Reserve>
      )}
      <StartBanner state={startState(run, overview)} />
      {/* late blocks keep their space from the first paint (components/Reserve.tsx); on a first visit, the earnings card's
          own height when it will show (a paper run that is not over) */}
      {run.kind === "paper" && <Reserve id="lines" base={0}><Suspense fallback={null}><Lines viewer="owner" headlines={!ended} fresh={newsFresh} held={book ? book.positions.map((p) => p.symbol) : undefined} /></Suspense></Reserve>}
      </div>

      {note && <DailyNoteCard note={note} />}
      {run.kind === "replay" && (
        <section className="card" aria-labelledby="last-h">
          <h2 id="last-h">{lastDay ? `Trades on ${day(lastDay.session)}, the last trading day` : "Trades"}</h2>
          {trades.isError ? <ErrorState what="Trades" error={trades.error} retry={() => trades.refetch()} />
            : trades.isPending ? <Skeleton variant="list" />
            : lastRows.length ? <TradeRows rows={lastRows} /> : <Empty>No trades yet.</Empty>}
        </section>
      )}
    </>
  );
}
