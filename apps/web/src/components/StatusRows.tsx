// v4 Home (docs/design/mobile_first_v4.md, "Home" and mockups/v4/home.png): status rows that open sheets, the paper
// pot, top holdings and a Details section. One thing per screen: the pot; the facts above it stay visible (a halt, the
// engine being off, the experiment), and their explanations sit one tap away in a bottom sheet.
import { flushSync } from "react-dom";
import { openWhenReady, shareTile, useSharedName } from "../lib/sharedTile";
import { QueryClientContext } from "@tanstack/react-query";
import { Suspense, lazy, memo, useContext, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { Overview, Run } from "../lib/api";
import { type Book, bookChecks, holdingView } from "../lib/book";
import { TEST_PHASE, ruleName } from "../lib/explain";
import { experimentTag, experimentsFrom, multiDayFrom, noDecisionText, parseRetired, retiredText, reviewLine } from "../lib/experiment";
import { money, px, signedMoney, timeBoth } from "../lib/fmt";
import { LEVELS } from "../lib/model";
import { ExperimentSheetBody, engineDetail } from "./Experiment";
import { Sheet } from "./Sheet";
import { StockBadge, tint } from "./StockBadge";
import { CA_REASON, caNotes, onDay } from "../lib/corpactions";
import { exitKinds } from "../lib/engineevents";
import { type PricedBook, markOf } from "../lib/marks";
import { DayChange } from "./Marks";
import { Tick } from "./Tick";
import { NAME, REPO_DIR } from "../brand/brand";
import type { Freshness } from "../lib/freshness";
import { FreshNote } from "./Fresh";
import { dataLate, dayText, lateText } from "../lib/nextaction";
import { type StopFacts, UNKNOWN_STOPS, holdingsLine, salesLine, stopFacts } from "../lib/stopfacts";

type Tone = "breach" | "warn" | "info" | "neutral" | "exp";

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

/** True when the phone halt bar shows every item of the risk row (all of them are red kinds). */
export const allRed = (risk: { items: string[]; red?: string[] }) =>
  risk.items.length > 0 && risk.items.every((t) => risk.red?.includes(t));

/** The rows above the pot, in order: a halt or breach, the engine off, a broken safety check of the multi-day book,
 *  then the experiment (or the test phase when no experiment runs). Never hidden; only their explanations are.
 *  Memoised: a streamed price re-renders Home about once a second and none of these rows depends on it. Of the engine
 *  chip only `asleep` and `note` are read here (its `sub` counts seconds). */
export const HomeStatus = memo(function HomeStatus({ run, overview, risk, engineLive, engine, book, events }: {
  run: Run; overview: Overview; risk: { severity: "ok" | "warn" | "breach"; items: string[]; red?: string[] } | undefined;
  engineLive: boolean; book: Book | undefined;
  /** kb_health's events when a page already fetched them (a `multi_day_data_late` while the engine is not live) */
  events?: LateEvents;
  /** The header chip's state (Shell.engineChip): asleep outside market hours is a calm row, not the warning. */
  engine?: { asleep: boolean; note: string; journal?: boolean; late?: boolean };
}) {
  const active = run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status);
  const exps = experimentsFrom(engineDetail(overview.heartbeat)).filter((e) => e.experiment);
  const md = multiDayFrom(engineDetail(overview.heartbeat));
  const retired = md?.rules.find((r) => r.retired) ?? null;
  const checks = book && book.session ? bookChecks(book, exitKinds(md)) : null;
  // W-2 (third audit): what the holdings have at the broker, from the book's own stop state; never a fixed sentence
  const stops = stopFacts(run.kind === "paper" ? book : null, exitKinds(md), (md?.rules ?? []).filter((r) => !r.retired).map((r) => r.rule),
    exps.find((e) => e.retirePct !== null)?.retirePct ?? null);
  const unprotected = checks ? checks.missing : [];
  const offBooks = checks?.reconciled && !checks.reconciled.ok;
  const rows: ReactNode[] = [];
  if (risk && risk.severity !== "ok") {
    const first = risk.items[0] ?? (risk.severity === "breach" ? "A limit or safety halt is in force" : "Heads up");
    rows.push(
      <StatusRow key="risk" tone={risk.severity === "breach" || risk.red?.length ? "breach" : "warn"} phoneDup={allRed(risk)}
        title={risk.severity === "breach" || risk.red?.length ? "Limit or safety halt in force" : "Heads up"}
        text={<>{first}{risk.items.length > 1 ? <span className="muted"> · {risk.items.length - 1} more</span> : null}</>}>
        <ul className="sheet-list">{risk.items.map((t) => <li key={t}>{t}</li>)}</ul>
        <p className="muted">{NAME} applies its limits by itself. {holdingsLine(stops)}</p>
        <p><Link to="/safety">Safety</Link></p>
      </StatusRow>,
    );
  }
  if (active && engine?.journal)
    rows.push(
      <StatusRow key="off" tone="breach" phoneDup title="Stopped: its journal is damaged" text={engine.note}>
        <Suspense fallback={null}><JournalSteps stops={stops} /></Suspense>
        <p><Link to="/safety">Safety</Link></p>
      </StatusRow>,
    );
  else if (active && !engineLive && engine?.asleep)
    rows.push(
      <StatusRow key="off" tone="neutral" title="The engine is asleep" text={engine.note}>
        <p>The market is closed, so nothing would trade now anyway. The Mac that runs the engine is off on purpose at night: it shuts down
          at 22:20 CET and starts again on weekdays at 13:45 CET, before the US market opens (15:30 CET; 14:30 in the weeks when the US and
          Europe change their clocks on different dates).</p>
        <p className="muted">The stocks held overnight stay as they are. The multi-day rule sells only at a close, by its own list.</p>
      </StatusRow>,
    );
  else if (active && !engineLive)
    rows.push(
      <StatusRow key="off" tone="warn" title={engine?.late ? `${NAME} hasn't started` : `${NAME} is not running`} text={engine?.note || `${NAME} is not running · no new trades until it is back`}>
        <p>{engine?.late
          ? "The Mac should have started the engine by now, and it has not checked in. The market is not open yet: start it before the open."
          : "The market is open, but nothing new trades until the engine runs again."} Start it on your Mac: open Terminal in
          the <code className="num">{REPO_DIR}</code> folder and run <code className="num">./scripts/run_engine.sh</code>.</p>
        <p className="muted">Stocks already held stay held. {holdingsLine(stops, NAME)}</p>
      </StatusRow>,
    );
  if (unprotected.length || offBooks)
    rows.push(
      <StatusRow key="book" tone="breach" title="The multi-day book needs attention" phoneDup
        text={unprotected.length ? `${unprotected.length} stock${unprotected.length === 1 ? " has" : "s have"} no safety stop` : `${NAME}'s books and the broker disagree`}>
        {unprotected.length > 0 && <p>No safety stop at the broker for {unprotected.join(", ")}. {NAME} places it again.</p>}
        {offBooks && <p>{NAME}'s books and the broker disagree. Buying stops until the two match again.</p>}
        <p><Link to="/positions">Positions</Link></p>
      </StatusRow>,
    );
  rows.push(...noDecisionRows(md, engineLive ? null : events, stops));
  if (run.kind === "replay")
    rows.push(
      <StatusRow key="replay" tone="neutral" title="Replay, not live trading" text="Replay on past data, not live trading">
        <p>This run was played on past market data with the Balanced rules and the shadow cost model.</p>
      </StatusRow>,
    );
  else if (retired) {
    const r = parseRetired(retired.note ?? "");
    rows.push(
      <StatusRow key="ended" tone="warn" title={ruleName(retired.rule)} text={`Experiment ended: ${ruleName(retired.rule)} retired`}>
        <p>{retiredText(ruleName(retired.rule), r.fellPct, r.session)}</p>
        {exps[0] && <ExperimentSheetBody e={exps[0]} />}
      </StatusRow>,
    );
  } else if (exps.length) {
    // #1289: from 7 Berlin days before the experiment's end date, one line under its label (heartbeat ends_on)
    const review = reviewLine(exps[0].endsOn, new Date());
    rows.push(
      <StatusRow key="exp" tone="exp" title={ruleName(exps[0].strategy)} text={review
        ? <>{experimentTag(exps[0])}<span className="status-review">{review}</span></> : experimentTag(exps[0])}>
        <ExperimentSheetBody e={exps[0]} md={md} />
      </StatusRow>,
    );
  } else if (run.kind === "paper")
    rows.push(
      <StatusRow key="phase" tone="info" title="Paper only" text={`Paper only: ${NAME} is testing its systems`}>
        <p>{TEST_PHASE.text}</p>
        <p><a href={TEST_PHASE.url} target="_blank" rel="noopener noreferrer">{TEST_PHASE.link}<span className="sr-only"> (opens in a new tab)</span></a></p>
      </StatusRow>,
    );
  return rows.length ? <div className="status-rows">{rows}</div> : null;
}, (a, b) => a.run === b.run && a.overview === b.overview && a.risk === b.risk && a.engineLive === b.engineLive && a.book === b.book
  && a.events === b.events && a.engine?.asleep === b.engine?.asleep && a.engine?.note === b.engine?.note && a.engine?.late === b.engine?.late);

type LateEvents = Parameters<typeof dataLate>[1];

/** #645 (M12 3.11): the daily prices of a session missed their deadline (03:30 ET the night after it): the heartbeat's
 *  `multi_day.data_late`, or a `multi_day_data_late` event while the engine is not live. One amber row per session; it
 *  replaces the rule's own "no decision today: daily store not refreshed" row, which says the same (one row per
 *  cause). Home and Engine. */
function lateRows(md: ReturnType<typeof multiDayFrom>, events: LateEvents | undefined, stops: StopFacts): { rows: ReactNode[]; late: boolean } {
  const late = md ? dataLate(md.raw, events) : [];
  return { late: late.length > 0, rows: late.slice(0, 1).map((l) => (
    <StatusRow key={`late-${l.session}`} tone="warn" title="Waiting for the daily prices" text={lateText(l)}>
      <p>{NAME} decides after a close from that day's prices. The prices for {dayText(l.session)} were due by 03:30 ET and are not in yet,
        so the multi-day rule makes no new decision until they arrive. {salesLine(stops)}</p>
      <p className="muted">At the Mac: run <code className="num">./scripts/fetch_daily.sh</code> and see <code className="num">logs/fetch_daily.log</code>.</p>
    </StatusRow>
  )) };
}

/** Product, 16 Nov 2026: a skipped decision (the daily prices were not refreshed, or their check failed) is a fact the
 *  stakeholder sees without a tap: the rule's decision for that session did not happen. Home and Engine.
 *  `stops`: what the holdings have at the broker (lib/stopfacts.ts); unknown says nothing about stop orders. */
export function noDecisionRows(md: ReturnType<typeof multiDayFrom>, events?: LateEvents, stops: StopFacts = UNKNOWN_STOPS): ReactNode[] {
  const late = lateRows(md, events, stops);
  return [...caRows(md, stops), ...late.rows, ...(md?.rules ?? []).filter((r) => !r.retired && r.note && /^no decision today/i.test(r.note)
    && !(late.late && /daily store not refreshed/i.test(r.note))).map((r) => (
    <StatusRow key={`nd-${r.rule}`} tone="warn" title="No decision today" text={`No decision today: ${ruleName(r.rule)} skipped its decision`}>
      <p>{noDecisionText(r.note!)}</p>
      <p className="muted">{ruleName(r.rule)} decides after a close and trades at the next close. This session's decision was skipped, so it bought and
        sold nothing new. {holdingsLine(stops)}</p>
      <p className="muted" style={{ fontSize: "var(--t-sm)" }} title="engine note">{r.note}</p>
    </StatusRow>
  ))];
}

/** #266: a held stock with a split, spin-off, merger or ticker change announced, and a session the list couldn't be
 *  read (no new buys then). Amber: something to know, not a halt. */
function caRows(md: ReturnType<typeof multiDayFrom>, stops: StopFacts): ReactNode[] {
  const { held, unread } = caNotes(md?.raw);
  return [
    ...held.map((a) => (
      <StatusRow key={`ca-${a.symbol}`} tone="warn" title={`${a.symbol}: ${a.action} coming`} text={`${a.symbol}: ${a.action} on ${onDay(a.on)}`}>
        <p>{a.symbol}, which {NAME} holds, has a {a.action} announced for {onDay(a.on)}. The engine does not handle this yet, so check the holding before then.</p>
        <p className="muted">{CA_REASON} It keeps the stocks it already holds. {holdingsLine(stops)}</p>
        <p className="muted" style={{ fontSize: "var(--t-sm)" }} title="engine note">{a.line}</p>
      </StatusRow>
    )),
    ...unread.slice(0, 1).map((u) => (
      <StatusRow key="ca-unread" tone="warn" title="No new buys this session" text="No new buys this session: corporate actions couldn't be read">
        <p>The list of announced corporate actions couldn't be read, so the multi-day rule buys nothing new this session. {salesLine(stops)}</p>
        <p className="muted" style={{ fontSize: "var(--t-sm)" }} title="engine note">{u}</p>
      </StatusRow>
    )),
  ];
}

/** Stakeholder, 16 Nov 2026: an ended run is on screen while a newer run is scheduled (or already running). One row
 *  says so; its sheet can switch to the new run. */
export function NewRunRow({ next, overview, onShow }: { next: Run; overview: Overview; onShow?: () => void }) {
  const d = engineDetail(overview.heartbeat) as { next_open?: unknown } | null;
  const open = typeof d?.next_open === "string" && Number.isFinite(Date.parse(d.next_open)) ? d.next_open : null;
  const lv = next.level ? LEVELS[next.level].name : null;
  const when = next.status === "scheduled" ? (open ? `starts at the open, ${timeBoth(open)}` : "starts at the next open") : "running now";
  return (
    <div className="status-rows">
      <StatusRow tone="info" title="New run" text={`New run: ${money(next.amount_usd).replace(".00", "")}${lv ? ` · ${lv}` : ""} · ${when}`}>
        <p>A new paper run of {money(next.amount_usd)}{lv ? ` at ${lv}` : ""} {next.status === "scheduled" ? `is scheduled: it ${when}` : "is running"}.
          The figures below belong to the last run, which has ended.</p>
        {onShow && <button type="button" className="primary sheet-cta" onClick={onShow}>Show the new run</button>}
      </StatusRow>
    </div>
  );
}

// ---------------------------------------------------------------- top holdings

export interface HoldingRowData { key: string; symbol: string; value: number; gain: number | null; to: string;
  bar: { stop: number; now: number; target: number } | null; sub: string | null;
  /** Today's change against the previous close, in percent: only while the prices are live (lib/marks.ts). */
  day?: number | null;
  /** W6-5 (#1579): the price is not live ("as of 10:02 ET", "no trade yet today": lib/book.markNote) */
  note?: string | null;
  /** A multi-day holding (its figures can be live); a day position's come from the engine's ledger. */
  book?: boolean }

type IntradayPos = { qty: number; fill: number | null; stop: number; target: number; status: string; last: number | null; trade_id: number };

/** Intraday positions (the ledger) and the multi-day book's stocks, biggest first. With `live` (lib/marks.liveBook) a
 *  book row's value and gain are at the price now and it carries today's change; without it they are at the close
 *  mark. The order is by the value at the booked close either way, so rows do not swap places as prices move. */
export function holdingRows(positions: Record<string, IntradayPos>, book: Book | undefined, live?: PricedBook | null): HoldingRowData[] {
  const rows: [number, HoldingRowData][] = Object.entries(positions).map(([s, p]) => {
    const now = p.last ?? p.fill, value = p.qty * (now ?? 0);
    return [value, { key: `d-${s}`, symbol: s, value, gain: p.fill !== null && p.last !== null ? (p.last - p.fill) * p.qty : null,
      to: `/positions/${p.trade_id}`, bar: now !== null && p.target > p.stop ? { stop: p.stop, now, target: p.target } : null,
      sub: p.status === "pending" ? "filling" : null }];
  });
  for (const p of book?.positions ?? []) {
    const v = holdingView(p, book!, markOf(live, p.symbol));
    rows.push([p.qty * p.mark, { key: `m-${p.rule}-${p.symbol}`, symbol: p.symbol, value: v.value, gain: v.gain, to: "/positions", bar: null,
      sub: `${ruleName(p.rule)}${v.days !== null ? ` · ${v.days} d` : ""}`, day: v.dayPct, note: v.note, book: true }]);
  }
  return rows.sort((a, b) => b[0] - a[0]).map((r) => r[1]);
}

/** #1332 b: the day's biggest movers, up and down, instead of the largest holdings (on a red day all three were red and
 *  said nothing): the biggest rise and the biggest fall first, then the next largest moves either way, shown from up to
 *  down. Only when every row has today's change (live prices); otherwise null and the largest holdings show, as before. */
export function movers<T extends { day?: number | null }>(rows: readonly T[], n = 3): T[] | null {
  if (rows.length <= n) return null;
  if (!rows.every((r) => typeof r.day === "number" && Number.isFinite(r.day))) return null;
  const d = (r: T) => r.day as number;
  const ups = rows.filter((r) => d(r) > 0).sort((a, b) => d(b) - d(a));
  const downs = rows.filter((r) => d(r) < 0).sort((a, b) => d(a) - d(b));
  const pick = new Set<T>([ups[0], downs[0]].filter((r): r is T => !!r));
  for (const r of [...rows].sort((a, b) => Math.abs(d(b)) - Math.abs(d(a)))) { if (pick.size >= n) break; pick.add(r); }
  return [...pick].slice(0, n).sort((a, b) => d(b) - d(a));
}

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
