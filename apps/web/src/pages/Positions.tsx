// v4 Positions (docs/design/mobile_first_v4.md, "Positions" and "Bottom sheet (position)"): what Kaibot holds now,
// and what it held. Open: the day's positions (the ledger) and the multi-day book (kb_book, folded in from the old
// Holdings page) as rows: name, one plain line, one number. Closed: the run's closed trades. A tap opens the position
// sheet; the full trade page is one more tap. No table scrolls sideways.
// Stakeholder, 19 Nov 2026: while the market is open and the paper account holds exactly the book, a multi-day holding's
// value, gain and change today are at the account's price now (lib/marks.ts); otherwise at its close mark, and the
// line under the count says which.
import { holding, noHoldings } from "../lib/startover";
import { RunBadges } from "../profiles/RunBadges";
import { PotRing } from "../components/PotRing";
import { inFilter } from "../lib/ring";
import { Fact } from "../components/Tone";
import "./positions.css";
import { RULE_WHAT } from "../lib/rulewhat";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { memo, useCallback, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookChecks } from "../components/Book";
import { engineDetail, experimentsOf } from "../components/Experiment";
import { PortfolioSeg } from "../components/SegLinks";
import { Tick } from "../components/Tick";
import { Sheet } from "../components/Sheet";
import { Accordion } from "../components/Accordion";
import { PRICE_SOURCE } from "../lib/ownernotes";
import { useRunCtx } from "../components/Shell";
import { Skeleton } from "../components/Skeleton";
import { Empty, ErrorState } from "../components/States";
import { StockBadge, tint } from "../components/StockBadge";
import { companyName } from "../lib/companies";
import { StockSummary } from "../components/StockSummary";
import { SectorWeights } from "../components/SectorWeights";
import { PriceChartBlock } from "../components/PriceChart";
import { useBook } from "../components/useBook";
import { api, type Trade } from "../lib/api";
import { type Book, type BookPosition, type LiveMark, holdingView } from "../lib/book";
import { exitText, ruleName } from "../lib/explain";
import { type Experiment, experimentTag, experimentView, findExperiment } from "../lib/experiment";
import { clock, dateEt, day, money, pct, px, R, shares, signedMoney } from "../lib/fmt";
import { sectorOf } from "../components/Book";
import { NAME } from "../brand/brand";
import { type Plan, type Sold, STATE_TEXT, bookLine, buyText, lineText, parsePlan, parseSold, reasonText, rowTag, readingsAsOf, soldPct, soldQtyText, sectorText, sellWhen } from "../lib/multiday";
import { poll } from "../lib/poll";
import { type Unfilled, exitKinds, unfilledFrom, unfilledLine } from "../lib/engineevents";
import { exitOf } from "../lib/exits";
import { multiDayFrom } from "../lib/experiment";
import { DayChange, useMarks } from "../components/Marks";
import { ExtendedPot, useExtended } from "../components/Extended";
import { extRow, rowLineText } from "../lib/extended";
import { FreshNote } from "../components/Fresh";
import { holdingsFreshness } from "../lib/freshness";
import { type BuyState, buyState, buyStateText, carriesFrom } from "../lib/carry";
import { carriedText, carriedToday, carryHold, carryHoldText, currentPlans, sessionDate } from "../lib/plantoday";
import { planNotes } from "../lib/planlate";
import { markOf, potLive } from "../lib/marks";
import { type HoldingRow, type SortDir, type SortKey, nearestSell, sectorName, sellShort, sortRows, totals, weightText } from "../lib/holdings";
import { BOOK_LEVELS } from "../lib/model";
import { useLayout } from "../lib/useLayout";

const PAGE = 50;
type IntradayPos = { qty: number; fill: number | null; stop: number; target: number; status: string; last: number | null; trade_id: number };
const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");
const pctOf = (a: number, b: number) => (b ? `${a >= 0 ? "+" : "−"}${Math.abs((a / b) * 100).toFixed(1)}%` : "");

/** `rank`: the value at the booked close, so rows keep their order while prices move. */
type Open =
  | { kind: "day"; symbol: string; p: IntradayPos; value: number; gain: number | null; rank: number }
  | { kind: "book"; symbol: string; p: BookPosition; value: number; gain: number; rank: number; day: number | null; note?: string | null };

/** W4-07 (#1221): Closed shows the multi-day rule's closed positions; with no day-trade row in the run, the empty
 *  day-trade list and its "0 total · page 1 of 1" pager are left out under them. */
export const dayListHidden = (rows: number, total: number, page: number, sold: number) => rows === 0 && total === 0 && page === 0 && sold > 0;

export function Positions() {
  const { run, overview } = useRunCtx();
  const layout = useLayout();
  // page map v6 (#1600): Open and Closed are segments of Portfolio with their own address (/positions?show=closed)
  const [params] = useSearchParams();
  const tab: "open" | "closed" = params.get("show") === "closed" ? "closed" : "open";
  const [page, setPage] = useState(0);
  const [sheet, setSheet] = useState<Open | Trade | null>(null);
  // S7-19 (#1659): the phone rows' order (the desktop table sorts by its own column headers)
  const [order, setOrder] = useState<PhoneSort>("value");
  const [only, setOnly] = useState<string | null>(null);
  const { book } = useBook(run);
  const mk = useMarks(run, overview);
  // #1070: outside the regular session, each holding's latest extended-hours price on its own line
  const ext = useExtended(run, book.data);
  const closed = useQuery({ queryKey: ["trades", run.id, page], queryFn: () => api.trades(run.id, PAGE, page * PAGE), placeholderData: keepPreviousData,
    enabled: tab === "closed" || run.kind === "replay" });
  const exps = experimentsOf(overview?.heartbeat);
  const b = book.data;
  // #229 (PR #247): the next close's plan, the book's stop line, and the sold holdings. Absent until 0020 and the
  // engine code are live: then nothing new shows.
  const paper = run.kind === "paper";
  const planQ = useQuery({ queryKey: ["md-plan", run.id], queryFn: () => api.multidayPlan(run.id), enabled: paper, retry: false, ...poll(60_000) });
  const plans: Plan[] = parsePlan(planQ.data);
  // W6-24 (#1586): the newest SOLD_PAGE sold holdings, and "Show more" asks for SOLD_PAGE more; the limit is part of the
  // query key, so Activity and Results (other limits) never fill this list's cache
  const [soldLimit, setSoldLimit] = useState(SOLD_PAGE);
  const soldQ = useQuery({ queryKey: ["md-sold", run.id, soldLimit], queryFn: () => api.bookClosed(run.id, soldLimit), enabled: paper && tab === "closed",
    retry: false, placeholderData: keepPreviousData });
  const sold: Sold[] = parseSold(soldQ.data, soldLimit);
  // #333: orders the venue let expire at the close (kb_health's events; the same query as Activity's and Engine's)
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: paper, retry: false, ...poll(60_000) });
  const line = bookLine((engineDetail(overview?.heartbeat) as { multi_day?: unknown } | null)?.multi_day, run.id);
  // Product, 24 Nov 2026: only a plan whose fill session is today's (New York date) or a later one; a plan of a past
  // session is history, never "planned buys" here (Activity says in one line how it ended; lib/plantoday.ts).
  const today = sessionDate();
  const current = currentPlans(plans, today);
  const tonight = current.flatMap((pl) => pl.orders.map((o) => ({ ...o, rule: pl.rule, fillsAt: pl.fillsAt as string | null, carriedFrom: null as string | null })));
  const unfilled = unfilledFrom(health.data?.events, run.id).filter((u) => u.session === today);
  const matchU = (rule: string, symbol: string, at: string | null) => unfilled.find((u) => u.rule === rule && u.symbol === symbol && (!at || u.session === at)) ?? null;
  // #366: a decision's buys still short after their fill session are carried at the next sessions' closes until the
  // next decision (multi_day_carry events, kb_health); each planned buy says where it stands (lib/carry.ts)
  const carries = carriesFrom(health.data?.events, run.id);
  // QA on #620: a past plan's buy the engine carries into today's close is a current order (lib/plantoday.ts)
  for (const c of carriedToday(plans, carries, today))
    if (!tonight.some((o) => o.rule === c.rule && o.symbol === c.symbol))
      tonight.push({ symbol: c.symbol, action: "buy", sharesNow: c.held, sharesTarget: c.target, why: c.why, state: "working", rule: c.rule, fillsAt: today, carriedFrom: c.from });
  // #621: the market filter holds the carried buys: one plain line instead of "sent again at today's close"
  const hold = carryHold(plans, carries, today);
  // M9 1.3 / 1.4 (#517, #518): a decision taken late, and a decision sent late (lib/planlate.ts)
  const notes = planNotes(plans, carries, today);
  const withCarry = tonight.map((o) => {
    const pl = current.find((x) => x.rule === o.rule);
    return pl && !o.carriedFrom && (o.action === "buy" || o.action === "resize") ? { ...o, carry: buyState(pl, o, carries, b, today) } : o;
  });
  const unmatched = unfilled.filter((u) => !tonight.some((o) => o.rule === u.rule && o.symbol === u.symbol && (!o.fillsAt || o.fillsAt === u.session)));
  const exits = exitKinds(multiDayFrom(engineDetail(overview?.heartbeat)));
  const live = run.kind === "paper" ? potLive(run, overview, b, undefined, mk.marks) : null;
  const open: Open[] = [
    ...Object.entries(live?.positions ?? {}).map(([symbol, p]): Open => {
      const now = p.last ?? p.fill ?? 0;
      return { kind: "day", symbol, p, value: p.qty * now, rank: p.qty * now, gain: p.fill !== null && p.last !== null ? (p.last - p.fill) * p.qty : null };
    }),
    ...(b?.positions ?? []).map((p): Open => {
      const v = holdingView(p, b!, markOf(live?.live ?? live?.engine, p.symbol));
      return { kind: "book", symbol: p.symbol, p, value: v.value, gain: v.gain, day: v.dayPct, note: v.note, rank: p.qty * p.mark };
    }),
  ].sort((x, y) => y.rank - x.rank);
  // for Tick: a change of source (live prices, the engine's row, close marks) replaces a figure without the tint of a move
  const from = live?.live ? "live" : live?.engine ? "engine" : "close";
  const openRef = useRef(open);
  openRef.current = open;
  const openSheet = useCallback((key: string) => { const o = openRef.current.find((x) => openKey(x) === key); if (o) setSheet(o); }, []);
  const invested = open.reduce((a, o) => a + o.value, 0);
  const pot = live?.pot ?? null;
  // #1324: the rule's name and tag per row only when more than one rule holds stocks
  const multiRule = new Set(open.map((o) => (o.kind === "book" ? o.p.rule : "day"))).size > 1;
  const tableRows: HoldingRow[] = open.map((o) => {
    if (o.kind === "day") return { key: openKey(o), symbol: o.symbol, rule: null, value: o.value, weight: pot ? o.value / pot : null, gain: o.gain,
      gainPct: o.gain !== null && o.p.fill ? (o.gain / (o.p.fill * o.p.qty)) * 100 : null, day: null, days: null, sector: null, sells: null };
    const v = holdingView(o.p, b!, markOf(live?.live ?? live?.engine, o.symbol));
    return { key: openKey(o), symbol: o.symbol, rule: o.p.rule, value: o.value, weight: pot ? o.value / pot : null, gain: o.gain, gainPct: v.gainPct,
      day: o.day ?? null, days: v.days, sector: sectorName(o.p.sector), sells: nearestSell(o.p.sellWhen) };
  });
  const expHeld = exps.find((e) => e.experiment && open.some((o) => o.kind === "book" && findExperiment(o.p.rule, [e])));
  // an open trade is not a closed one: Closed leaves it out (a replay's list has every trade)
  const closedRows = (closed.data?.rows ?? []).filter((t) => run.kind === "replay" || t.exit_ts);
  const showClosed = tab === "closed" || run.kind === "replay";
  // #1971: "0 open" only of a booked close, and as of it; before the run's first close the count is not known
  const countKnown = run.kind !== "paper" || (!!b && holding(b) !== null) || open.length > 0;
  const none = noHoldings(b, book.isError, !["ended", "stopped"].includes(run.status));

  // S7-20 (#1656): the stock sheet goes to the previous or next holding, in the order the rows are shown, without closing
  // colour v6 (#1947): the ring's filter: one sector (or cash) at a time, the list follows
  const secOf = (o: Open): string | null => (o.kind === "book" && typeof o.p.sector === "string" ? o.p.sector : null);
  const shownOpen = phoneOrder(open, order).filter((o) => inFilter(only, secOf(o)));
  const at = sheet && !("id" in sheet) ? shownOpen.findIndex((o) => openKey(o) === openKey(sheet)) : -1;
  const sheetNav = at < 0 || shownOpen.length < 2 ? undefined : {
    prev: at > 0 ? () => setSheet(shownOpen[at - 1]) : null, next: at < shownOpen.length - 1 ? () => setSheet(shownOpen[at + 1]) : null,
    prevLabel: at > 0 ? `Previous: ${shownOpen[at - 1].symbol}` : "Previous", nextLabel: at < shownOpen.length - 1 ? `Next: ${shownOpen[at + 1].symbol}` : "Next" };
  // owner, 22 Dec 2026: the pot as a ring. Only of a pot and a book that were read: all cash is a ring too, day one is none
  const ring = !showClosed && countKnown && pot !== null && pot > 0
    ? <PotRing stocks={open.map((o) => ({ symbol: o.symbol, value: o.value, sector: secOf(o) }))} cash={Math.max(0, pot - invested)} pot={pot} limit={run.level ? BOOK_LEVELS[run.level].sectorPct : null} only={only} onOnly={setOnly} /> : null;
  const list = open.length ? (
            <>
            {/* #1324: from 761 px a table (pos-table); phones keep the rows (pos-rows) */}
            {/* P7-15 (#1678): only the layout this width shows is drawn (lib/useLayout) */}
            {only === "cash" && pot !== null && <p className="muted num">Cash: {money(Math.max(0, pot - invested))} kept aside, no stock.</p>}
            {layout !== "phone" && <HoldingsTable rows={tableRows.filter((r) => inFilter(only, open.find((o) => openKey(o) === r.key) ? secOf(open.find((o) => openKey(o) === r.key)!) : null))} pot={pot} multiRule={multiRule} onOpen={openSheet} />}
            {/* S7-19 (#1655): phones sort the rows by value, today's change or the result since bought */}
            {layout !== "wide" && open.length > 1 && (
              <div className="chips pos-sort phone-only" role="group" aria-label="Sort by">
                {PHONE_SORTS.map(([k, l]) => <button key={k} type="button" className="chip-btn" aria-pressed={order === k} onClick={() => setOrder(k)}>{l}</button>)}
              </div>
            )}
            {layout !== "wide" && <ul className="rows pos-rows tinted" aria-label={!multiRule && expHeld ? `Open now · ${ruleName(expHeld.strategy)}: ${experimentTag(expHeld)}` : "Open now"}>
              {shownOpen.map((o) => {
                const key = openKey(o);
                // one line of tags: the plan's tag joins the experiment's, so it adds no height when it arrives
                const fx = o.kind === "book" ? findExperiment(o.p.rule, exps) : null, x = fx ? experimentTag(fx) : null, t = o.kind === "book" ? rowTag(current, o.p.rule, o.symbol) : null;
                const sub = o.kind === "day"
                  ? `${shares(o.p.qty)} · in at ${px(o.p.fill)}${o.p.status === "pending" ? " · filling" : ""}`
                  : `${shortName(o.symbol) ? `${shortName(o.symbol)} · ` : ""}${multiRule ? `${ruleName(o.p.rule)} · ` : ""}${shares(o.p.qty)}${holdingView(o.p, b!).days !== null ? ` · ${holdingView(o.p, b!).days} days` : ""}`;
                const xr = o.kind === "book" ? extRow(ext, o.symbol, o.p.mark) : null;
                // #1324: no "Experiment" tag on every row while one rule holds the book: the row above the list says it once
                return <OpenRow key={key} rowKey={key} symbol={o.symbol} sub={sub} exp={multiRule ? x : null} tag={t} value={o.value} gain={o.gain} ext={xr ? rowLineText(xr) : null}
                  day={o.kind === "book" ? o.day : undefined} note={o.kind === "book" ? o.note : null} book={o.kind === "book"} waiting={mk.waiting} from={from} onOpen={openSheet} />;
              })}
            </ul>}
            </>
          ) : book.isPending && run.kind === "paper" ? <Skeleton /> : book.isError ? null : (
            <Empty>{none.title === "Holdings" ? "" : `${none.title}. `}{none.line}</Empty>
          );
  return (
    <>
      <section aria-labelledby="pos-h" className="pos-head">
        <h1 id="pos-h" className="page-title">Portfolio</h1>
        {/* #359: no count while the book loads or failed (a "0 open" there reads as data); a space keeps the line's height */}
        <p className="muted num" style={{ margin: 0 }}>{countKnown ? <>{open.length} open{open.length || run.kind !== "paper" ? "" : " at the last close"}{open.length ? <> · <Tick value={invested} from={from}>{money(invested)}</Tick> invested</> : ""}
          {open.length && pot ? ` · ${Math.round((invested / pot) * 100)}% of the pot` : ""}</> : "\u00a0"}</p>
        <RunBadges run={run} />
        {open.some((o) => o.kind === "book") && <FreshNote f={paper && ["running", "paused"].includes(run.status) ? holdingsFreshness(live, b?.session, mk.watching, mk.pricesAt) : null} what="Holdings" />}
        {open.some((o) => o.kind === "book") && <ExtendedPot v={ext} />}
        {line && <p className={`muted num ${line.ended ? "loss" : ""}`} style={{ margin: 0 }} title={`peak ${money(line.peak)}, now ${money(line.equity)}`}>{lineText(line)}</p>}
        {layout !== "wide" && ring}
        <PortfolioSeg at={showClosed ? "closed" : "open"} />
      </section>

      {!showClosed && (
        <>
          {/* S7-8 (#1648): the experiment is said once, on Home and Rule; here the header's PAPER · EXP pill opens it */}
          {book.isError && <ErrorState compact what="The stocks in the pot" error={book.error} retry={() => book.refetch()} />}
          {/* desktop: the ring stands beside the list (from 1,280 px; below that, above it) */}
          {layout === "wide" && ring ? <div className="pos-cols">{ring}<div className="pos-main">{list}</div></div> : list}
          {/* S7-19 / S7-21 (#1655, #1679): the book's checks and the sector weights come after the holdings, so the rows
              start on the first screen of a phone and the table near the top on a desktop */}
          {b?.session && b.positions.length > 0 && <BookChecks b={b} exits={exits} />}
          {/* #1331: sector weights against the cap (web4; one block, the table and rows below are web7's) */}
          {b?.session && b.positions.length > 0 && <SectorWeights book={b} level={run.level} />}
          {/* below the list: the plan arrives after the rows, and must not push them down */}
          {notes.map((n) => (
            <div key={n.key} className="banner" role="status"><b>{ruleName(n.rule)}: {n.title}.</b> {n.text}
              {n.skipped.length > 0 && <ul style={{ margin: "var(--sp-2) 0 0", paddingLeft: "var(--sp-5)" }}>{n.skipped.map((x) => <li key={x.symbol}><b>{x.symbol}</b> was left out: {x.text}</li>)}</ul>}
            </div>
          ))}
          {hold && <p className="muted carry-hold" role="status">{carryHoldText(hold)}</p>}
          {(tonight.length > 0 || unmatched.length > 0) && <NextClose orders={withCarry.map((o) => ({ ...o, unfilled: matchU(o.rule, o.symbol, o.fillsAt) }))}
            extra={unmatched} today={today} />}
        </>
      )}

      {showClosed && (closed.isPending ? <Skeleton /> : closed.isError ? <ErrorState compact what="Trades" error={closed.error} retry={() => closed.refetch()} /> : (
        <>
          {sold.length > 0 && <SoldList sold={sold} more={sold.length >= soldLimit} loading={soldQ.isFetching && soldQ.isPlaceholderData}
            failed={soldQ.isError} onMore={() => setSoldLimit((n) => n + SOLD_PAGE)} />}
          {/* W4-07 (#1221): the multi-day rule books no trade rows; with closed positions above and no trade rows, the
              empty day-trade list and its "0 total" pager are not shown under them */}
          {dayListHidden(closedRows.length, closed.data.total - (closed.data.rows.length - closedRows.length), page, sold.length) ? null : <>
          {closedRows.length ? (
            <ul className="rows tinted" aria-label="Trades">
              {closedRows.map((t) => (
                <li key={t.id}>
                  <button type="button" className="row" style={tint(t.symbol)} aria-haspopup="dialog" onClick={() => setSheet(t)}>
                    <StockBadge symbol={t.symbol} size={44} />
                    <span className="row-mid"><b>{t.symbol}</b>
                      <span className="muted">{ruleName(t.strategy)} · {t.exit_ts ? exitText(t.exit_reason) : "open"} · {dateEt(t.entry_ts)}</span>
                      {(() => { const x = findExperiment(t.strategy, exps); return x && <ExpTag text={experimentTag(x)} />; })()}</span>
                    <span className="row-end num"><b className={tone(t.pnl_usd)}>{signedMoney(t.pnl_usd)}</b><span className="muted">{R(t.pnl_usd, t.risk_usd)}</span></span>
                  </button>
                </li>
              ))}
            </ul>
          ) : <Empty>No trades in this run yet. Each closed or open trade appears here with the reason it was made and how it closed.</Empty>}
          <nav aria-label="Pages" className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>Newer</button>
            <span className="num muted" aria-live="polite">{closedRows.length === closed.data.rows.length ? `${closed.data.total} total · ` : ""}page {page + 1} of {Math.max(1, Math.ceil(closed.data.total / PAGE))}</span>
            <button disabled={(page + 1) * PAGE >= closed.data.total} onClick={() => setPage(page + 1)}>Older</button>
          </nav>
          </>}
        </>
      ))}

      <Sheet side open={sheet !== null} onClose={() => setSheet(null)} title={sheet ? <span className="sheet-stock"><StockBadge symbol={sheet.symbol} size={40} />{sheet.symbol}</span> : ""} nav={sheetNav}>
        {sheet && ("id" in sheet ? <ClosedSheet t={sheet} exp={findExperiment(sheet.strategy, exps)} />
          : sheet.kind === "day" ? <DaySheet o={sheet} exps={exps} />
          : <BookSheet o={sheet} b={b!} exp={findExperiment(sheet.p.rule, exps)} exits={exits} live={markOf(live?.live ?? live?.engine, sheet.symbol)} />)}
      </Sheet>
    </>
  );
}

/** S7-19 (#1655): the company's name for a phone row's grey line, without its legal form ("NVIDIA", "Exxonmobil",
 *  "JPMorgan Chase"), so "NVIDIA · 38 shares · 4 days" stays one line at 390 px. Null when the list has no name. */
export function shortName(symbol: string): string | null {
  const n = companyName(symbol);
  if (!n || n === symbol) return null;
  let s = n.replace(/\s*\(.*\)$/, "");
  for (let i = 0; i < 3; i++)
    s = s.replace(/[,\s]+(Corporation|Corp\.?|Incorporated|Inc\.?|Holdings?|Company|Co\.?|& Co\.?|and Company|plc|PLC|Ltd\.?|Limited|N\.V\.|S\.A\.|Group|Class [A-C])$/i, "").trim();
  return s || n;
}

/** S7-19: the phone rows' sorts, largest first. A row without the figure (no price for today yet) goes last. */
export type PhoneSort = "value" | "day" | "gain";
const PHONE_SORTS: [PhoneSort, string][] = [["value", "Value"], ["day", "Today"], ["gain", "Since bought"]];
export function phoneOrder<T extends { value: number; gain: number | null; day?: number | null }>(rows: readonly T[], by: PhoneSort): T[] {
  // by value: the rows come sorted by their value at the booked close, so they keep their order while prices move
  if (by === "value") return [...rows];
  const f = (o: T) => (by === "gain" ? o.gain : o.day ?? null);
  return [...rows].sort((a, b) => {
    const x = f(a), y = f(b);
    if (x === null || x === undefined) return y === null || y === undefined ? 0 : 1;
    if (y === null || y === undefined) return -1;
    return y - x;
  });
}

const COLS: { key: SortKey | null; label: string; num?: boolean }[] = [
  { key: "stock", label: "Stock" }, { key: "weight", label: "Weight", num: true }, { key: "value", label: "Value", num: true },
  { key: "gain", label: "Since bought", num: true }, { key: "day", label: "Today", num: true }, { key: "days", label: "Held", num: true },
  { key: null, label: "Sells when (nearest)" },
];

/** #1324: the holdings as a table on desktop and tablet: sortable by any figure (buttons in real column headers with
 *  aria-sort), a total row equal to the header's invested amount, and a cash row (each sector's weight against the cap: web4's bars above). A row opens the
 *  same sheet as a phone row. */
function HoldingsTable({ rows, pot, multiRule, onOpen }: { rows: HoldingRow[]; pot: number | null; multiRule: boolean; onOpen: (key: string) => void }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: SortDir }>({ key: "weight", dir: "descending" });
  const list = sortRows(rows, sort.key, sort.dir);
  const t = totals(rows, pot);
  const press = (key: SortKey) => setSort((s) => ({ key, dir: s.key === key ? (s.dir === "descending" ? "ascending" : "descending") : key === "stock" ? "ascending" : "descending" }));
  return (
    <div className="pos-table-wrap">
      <table className="list pos-table" aria-label="Open positions">
        <thead><tr>{COLS.map((c) => (
          <th key={c.label} className={c.num ? "r" : undefined} aria-sort={c.key && sort.key === c.key ? sort.dir : undefined} scope="col">
            {c.key ? <button type="button" className="th-sort" onClick={() => press(c.key!)}>{c.label}<span aria-hidden="true">{sort.key === c.key ? (sort.dir === "descending" ? " ▾" : " ▴") : ""}</span></button> : c.label}
          </th>))}</tr></thead>
        <tbody>
          {list.map((r) => (
            <tr key={r.key} style={tint(r.symbol)}>
              <td><button type="button" className="pos-cell" aria-haspopup="dialog" onClick={() => onOpen(r.key)}>
                <StockBadge symbol={r.symbol} size={40} /><span><b>{r.symbol}</b> <span className="muted">{companyName(r.symbol) ?? ""}</span>
                  {multiRule && r.rule && <span className="muted"> · {ruleName(r.rule)}</span>}</span></button></td>
              <td className="r num">{weightText(r.weight)}</td>
              <td className="r num">{money(r.value)}</td>
              <td className="r num">{r.gain === null ? "—" : <><b className={tone(r.gain)}>{signedMoney(r.gain)}</b>{r.gainPct !== null && <span className="muted"> {pct(r.gainPct, 1)}</span>}</>}</td>
              <td className="r num">{r.day === null ? "—" : <span className={tone(r.day)}>{pct(r.day, 1)}</span>}</td>
              <td className="r num">{r.days === null ? "—" : `${r.days} d`}</td>
              <td className="muted" title={r.sells?.text}>{sellShort(r.sells)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr><th scope="row">Total</th><td className="r num">{weightText(t.weight)}</td><td className="r num"><b>{money(t.value)}</b></td>
            <td className="r num">{t.gain === null ? "—" : <b className={tone(t.gain)}>{signedMoney(t.gain)}</b>}</td><td /><td /><td /></tr>
          {t.cash !== null && <tr><th scope="row">Cash</th><td className="r num">{weightText(t.cashWeight)}</td><td className="r num">{money(t.cash)}</td><td /><td /><td /><td /></tr>}
        </tfoot>
      </table>
    </div>
  );
}

function ExperimentInfo({ e }: { e: Experiment }) {
  const v = experimentView(e);
  return <p style={{ margin: "0 0 var(--sp-3)" }}><span className="tag info exp-pill">{v.text}</span>{(v.cap || v.stop) && <span className="muted" style={{ display: "block", fontSize: "var(--t-sm)", marginTop: "var(--sp-2)" }}>{[v.cap, v.stop].filter(Boolean).join(" · ")}</span>}</p>;
}

/** The row's experiment tag: one word, as on Activity (mobile audit, 4 Dec 2026: the whole sentence, "Experiment: ten-year
 *  test being re-run", broke into four lines beside a six-figure value at 320 px). The sentence stays in the tooltip, for
 *  screen readers, in the banner above the list and in the row's sheet. */
export function ExpTag({ text }: { text: string }) {
  return <span className="row-tag" title={text}><span aria-hidden="true">Experiment</span><span className="sr-only">{text}</span></span>;
}

const openKey = (o: Open) => `${o.kind}-${o.symbol}-${o.kind === "book" ? o.p.rule : ""}`;

/** One open row. Memoised on its figures and words (all primitives, and a stable `onOpen`): a streamed price
 *  re-renders only the rows whose figures moved, never the whole list. */
const OpenRow = memo(function OpenRow({ rowKey, symbol, sub, exp, tag, value, gain, day, book, waiting, from, onOpen, ext = null, note = null }: { rowKey: string; symbol: string;
  /** #1070: the extended-hours line ("After hours · 18:42 ET: $161.20 (+0.36%)"), apart from the booked figures */ ext?: string | null;
  sub: string; exp: string | null; tag: string | null; value: number; gain: number | null; day?: number | null; book: boolean; waiting: boolean; from: string;
  /** W6-5 (#1579): the price's age when it is not live */ note?: string | null;
  onOpen: (key: string) => void }) {
  return (
    <li>
      <button type="button" className="row" style={tint(symbol)} aria-haspopup="dialog" onClick={() => onOpen(rowKey)}>
        <StockBadge symbol={symbol} size={44} />
        <span className="row-mid">
          <b>{symbol}</b>
          <span className="muted">{sub}</span>
          {ext && <span className="muted ext-row num">{ext}</span>}
          {book && (exp || tag) ? <span className="row-tags">{exp && <ExpTag text={exp} />}{tag && <span className="row-plan">{tag}</span>}</span> : null}
        </span>
        <span className="row-end num"><b><Tick value={value} from={from}>{money(value)}</Tick></b>
          {gain !== null && <Tick value={gain} from={from} className={tone(gain)}>{signedMoney(gain)}</Tick>}
          {book && <DayChange pct={day} waiting={waiting} note={note} />}</span>
      </button>
    </li>
  );
});

function Bar({ stop, now, target }: { stop: number; now: number; target: number }) {
  const at = Math.max(0, Math.min(1, (now - stop) / (target - stop || 1)));
  return (
    <div className="sheet-bar">
      <span className="pbar wide" role="img" aria-label={`Price ${px(now)} between stop ${px(stop)} and target ${px(target)}`}><i style={{ left: `${at * 100}%` }} /></span>
      <div className="sheet-bar-ends num"><span>Stop {px(stop)}</span><span>Now {px(now)}</span><span>Target {px(target)}</span></div>
    </div>
  );
}

function Figure({ value, gain, base, from }: { value: number; gain: number | null; base: number; from?: string }) {
  return <p className="sheet-figure num"><b><Tick value={value} from={from}>{money(value)}</Tick></b>{gain !== null && <> <Tick value={gain} from={from} className={tone(gain)}>{signedMoney(gain)} · {pctOf(gain, base)}</Tick></>}</p>;
}

/** A day position: where the price is between stop and target, what it costs if the stop is hit, the rule. */
function DaySheet({ o, exps }: { o: Extract<Open, { kind: "day" }>; exps: Experiment[] }) {
  const { p } = o;
  const t = useQuery({ queryKey: ["trade", String(p.trade_id)], queryFn: () => api.trade(p.trade_id) });
  const rule = t.data?.trade.strategy;
  const now = p.last ?? p.fill ?? p.stop;
  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>{companyName(o.symbol)} · {shares(p.qty)}</p>
      <Figure value={o.value} gain={o.gain} base={(p.fill ?? now) * p.qty} />
      <Bar stop={p.stop} now={now} target={p.target} />
      {rule && findExperiment(rule, exps) && <ExperimentInfo e={findExperiment(rule, exps)!} />}
      <div className="kv">
        <span>Bought</span><span /><span className="v">{t.data ? `${dateEt(t.data.trade.entry_ts)} ${clock(t.data.trade.entry_ts)}` : ""} at {px(p.fill)}</span>
        {rule && <><span>Rule</span><span /><span className="v">{ruleName(rule)}</span></>}
        {rule && RULE_WHAT[rule] && <><span>Why</span><span /><span className="v">It {RULE_WHAT[rule]}</span></>}
        {p.fill !== null && <><span>If it hits the stop</span><span /><span className="v loss">{signedMoney((p.stop - p.fill) * p.qty)}</span></>}
      </div>
      <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{NAME} manages each trade itself; the stop and target rest at the broker.</p>
      <StockSummary symbol={o.symbol} hideEmpty />
      <Link to={`/positions/${p.trade_id}`} className="btn sheet-cta">Full trade details</Link>
    </>
  );
}

/** A multi-day holding (the former Holdings page's detail). With `live` (the paper account's price now, lib/marks.ts)
 *  every figure is at that price and the day's change is shown; without it, at the close mark. */
export function BookSheet({ o, b, exp, exits, live }: { o: Pick<Extract<Open, { kind: "book" }>, "symbol" | "p">; b: Book; exp: Experiment | null;
  exits?: Record<string, string>; live?: LiveMark | null }) {
  const { p } = o;
  const v = holdingView(p, b, live);
  // #359: a rule that sells by its target list has no stop by design (lib/exits.exitOf, as the book strip says), so a
  // missing stop there is not a problem and nothing is placed again.
  const byList = !p.stop && exitOf(p, exits) === "target_list";
  const stopRow = <><span>Safety stop at the broker</span><span /><span className={`v ${p.stop || byList ? "" : "loss"}`}>{p.stop
    ? `${px(p.stop.price)} · ${p.stop.state === "resting" ? "in place" : p.stop.state === "re-arming" ? "being placed again" : "missing"}${v.stopBelowPct !== null ? ` · ${v.stopBelowPct.toFixed(1)}% below` : ""}`
    : byList ? "none by design: the rule sells by its list at a close" : `none: ${NAME} places it again`}</span></>;
  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>{companyName(o.symbol)} · {shares(p.qty)} · {ruleName(p.rule)}</p>
      {/* S7-20 (#1656): first what the owner looks for (the value and its result, the chart, the price bought at and now,
          today, when it sells); the rest one tap away under "More about the holding" */}
      <Figure value={v.value} gain={v.gain} base={p.qty * p.avgCost} from={live ? "live" : "close"} />
      {exp && <ExperimentInfo e={exp} />}
      {/* #1331: the stock's 90-day price with its 100-day average and the buy (kb_price_history, #1354) */}
      <PriceChartBlock symbol={o.symbol} mark={p.opened ? { session: p.opened, label: "Bought", price: p.avgCost } : null} />
      <div className="facts tfill t-violet">
        <Fact icon="stocks" k="Shares">{shares(p.qty)}</Fact>
        <Fact icon="buy" k="Bought at">{px(p.avgCost)} a share</Fact>
        {live ? <><Fact icon="clock" k="Price now"><Tick value={v.price}>{px(v.price)}</Tick></Fact>
          {v.day !== null && v.dayPct !== null && <Fact icon="gauge" k="Today"><Tick value={v.day} className={tone(v.day)}>{signedMoney(v.day)} · {pct(v.dayPct)}</Tick></Fact>}</>
          : <Fact icon="clock" k="Price at the close">{px(p.mark)}{p.priced ? "" : " (last known)"}</Fact>}
        {/* a stop that is not in place is never folded away */}
        {!(p.stop?.state === "resting" || byList) && <div className="fact kv">{stopRow}</div>}
      </div>
      {(() => {
        const rs = sellWhen(p.sellWhen);
        return rs.length > 0 && (
          <>
            <h3 className="sheet-sub">Sells when</h3>
            {/* W4-08 (#1223): these are the readings of one decision, dated, not of now */}
            {readingsAsOf(rs) && <p className="muted" style={{ fontSize: "var(--t-sm)", margin: "0 0 var(--sp-2)" }} data-note="readings-as-of">{readingsAsOf(rs)}</p>}
            <ul className="sell-when">{rs.map((r) => <li key={r.code} className={r.met ? "met" : ""}>{r.met && <b>Met: sells at the next close. </b>}{r.text}</li>)}</ul>
          </>
        );
      })()}
      <Accordion title="More about the holding">
        <div className="kv">
          <span>Held</span><span /><span className="v">{v.days !== null ? `${v.days} days` : "—"}{p.opened ? ` · since ${day(p.opened)}` : ""}</span>
          {/* #1333 b, c: the same words as the table ("Weight"), and a sector's name, not its fund's ticker */}
          <span>Weight</span><span /><span className="v">{v.share !== null ? `${(v.share * 100).toFixed(1)}% of the pot` : "—"}</span>
          <span>Sector</span><span /><span className="v">{sectorName(sectorText(p.sector)) ?? sectorOf(p.symbol) ?? "not known"}</span>
          {(p.stop?.state === "resting" || byList) && stopRow}
          {p.dividends > 0 && <><span>Dividends</span><span /><span className="v">{money(p.dividends)}</span></>}
        </div>
        {RULE_WHAT[p.rule] && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>The rule {RULE_WHAT[p.rule]}. {live ? "Prices are live, from the paper account." : "Prices are at the last close."}</p>}
        {/* N12 (#724): a tick is not the engine's view; the stop line reads confirmed closes */}
        <p className="muted price-source" style={{ fontSize: "var(--t-sm)" }}>{PRICE_SOURCE}</p>
        <StockSummary symbol={o.symbol} hideEmpty />
      </Accordion>
      {/* #1333 e: the stock's own rows in Activity */}
      <Link to={`/activity?symbol=${encodeURIComponent(o.symbol)}`} className="btn sheet-cta">Orders for {o.symbol}</Link>
    </>
  );
}

/** #229 item 2: what the multi-day rule sends at the next close, and where each order stands. */
function NextClose({ orders, extra = [], today }: { orders: (ReturnType<typeof parsePlan>[number]["orders"][number] & { rule: string; fillsAt: string | null; unfilled?: Unfilled | null; carry?: BuyState; carriedFrom?: string | null })[];
  /** #333: today's orders not filled at the close that the plan no longer lists */ extra?: Unfilled[]; today?: string }) {
  const at = orders.find((o) => o.fillsAt)?.fillsAt ?? (extra.length ? today ?? null : null);
  const id = "nc-h";
  return (
    <section className="card next-close" aria-labelledby={id}>
      <h2 id={id} className="section-h" style={{ margin: 0 }}>{`At the ${at ? `close of ${day(at)}` : "next close"}`}</h2>
      <ul className="nc-list">{orders.map((o) => {
        const d = o.sharesTarget - o.sharesNow;
        const what = o.sharesTarget === 0 ? `Sell all ${o.sharesNow}` : d > 0 ? `${o.sharesNow ? "Add" : "Buy"} ${d}` : `Sell ${-d}`;
        const plan = <>{what} share{Math.abs(d) === 1 && o.sharesTarget !== 0 ? "" : "s"}{o.why ? ` · ${d < 0 || o.sharesTarget === 0 ? reasonText(o.why) : buyText(o.why)}` : ""}</>;
        // #366: once the fill session is over a buy says where it stands: filled, carried, waiting or skipped (and why)
        const c = o.carry && o.carry.kind !== "order" ? buyStateText(o.carry) : null;
        return (
          <li key={`${o.rule}-${o.symbol}`}>
            <StockBadge symbol={o.symbol} size={40} />
            <span className="nc-mid"><b>{o.symbol}</b><span className="muted">{c ? <>{plan}{c.line ? <> · {c.line}</> : null}</>
              : o.unfilled ? unfilledLine(o.unfilled) : o.carriedFrom ? <>{plan} · {carriedText({ from: o.carriedFrom })}</> : plan}</span></span>
            {c ? <span className={`nc-state ${c.tone}`}>{c.tag}</span>
              : o.unfilled ? <span className="nc-state canceled">not filled</span>
              : o.carriedFrom ? <span className="nc-state">carried</span>
              : <span className={`nc-state ${o.state}`}>{STATE_TEXT[o.state]}{o.state === "working" && o.sharesNow > 0 && o.sharesTarget > o.sharesNow ? ` · ${o.sharesNow} of ${o.sharesTarget} held` : ""}</span>}
          </li>
        );
      })}{extra.map((u) => (
        <li key={`u-${u.rule}-${u.symbol}-${u.ts}`}>
          <StockBadge symbol={u.symbol} size={40} />
          <span className="nc-mid"><b>{u.symbol}</b><span className="muted">{unfilledLine(u)}</span></span>
          <span className="nc-state canceled">not filled</span>
        </li>
      ))}</ul>
    </section>
  );
}

/** W6-24 (#1586): how many sold holdings the Closed list asks for at a time. */
export const SOLD_PAGE = 50;

/** #229 item 4: the multi-day book's sold holdings, newest first (the Sold tab of the boards, under Closed). W6-24:
 *  with `more`, the list may hold older ones: it says it shows the newest and offers "Show more". */
export function SoldList({ sold, more = false, loading = false, failed = false, onMore }: { sold: Sold[]; more?: boolean; loading?: boolean;
  failed?: boolean; onMore?: () => void }) {
  return (
    <ul className="rows" aria-label="Sold from the pot">
      <li><h2 className="day-head">Sold from the pot</h2>
        {more && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0, padding: "0 var(--sp-4) var(--sp-2)" }}>The newest {sold.length}; older ones with “Show {SOLD_PAGE} more” at the end.</p>}</li>
      {sold.map((x) => (
        <li key={`${x.rule}-${x.symbol}-${x.closed}`}><div className="row">
          <StockBadge symbol={x.symbol} size={44} />
          {/* #1333 a: the result in $ and %, then the date, then why; the share count only in the line */}
          <span className="row-mid"><b>{x.symbol}</b>
            <span className="muted">{day(x.closed)} · {reasonText(x.reason)}{x.days !== null ? ` · held ${x.days} days` : ""} · {soldQtyText(x.qty)}</span></span>
          <span className="row-end num"><b className={tone(x.pnl)}>{x.pnl === null ? "—" : signedMoney(x.pnl)}</b>{soldPct(x) !== null && <span className={tone(x.pnl)}>{pct(soldPct(x)!, 1)}</span>}</span>
        </div></li>
      ))}
      {more && onMore && <li style={{ padding: "var(--sp-3) var(--sp-4)" }}>
        <button type="button" className="full-sm" disabled={loading} onClick={onMore}>{loading ? "Loading…" : `Show ${SOLD_PAGE} more`}</button>
        {failed && <span className="loss" role="alert" style={{ marginLeft: "var(--sp-2)", fontSize: "var(--t-sm)" }}>Couldn't load more. Try again.</span>}</li>}
    </ul>
  );
}

function ClosedSheet({ t, exp }: { t: Trade; exp: Experiment | null }) {
  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>{companyName(t.symbol)} · {shares(t.qty)} · {ruleName(t.strategy)}</p>
      <p className="sheet-figure num"><b className={tone(t.pnl_usd)}>{signedMoney(t.pnl_usd)}</b> <span className="muted">{R(t.pnl_usd, t.risk_usd)}</span></p>
      {exp && <ExperimentInfo e={exp} />}
      <div className="facts tfill t-violet">
        <Fact icon="buy" k="In">{dateEt(t.entry_ts)} {clock(t.entry_ts)} at {px(t.entry_px)}</Fact>
        <Fact icon="clock" k="Out">{t.exit_ts ? `${clock(t.exit_ts)} at ${px(t.exit_px)}` : "still open"}</Fact>
        <Fact icon="warn" k="Why it closed">{exitText(t.exit_reason)}</Fact>
        {t.verdict && <Fact icon="news" k="News check">{t.verdict}</Fact>}
      </div>
      <StockSummary symbol={t.symbol} hideEmpty />
      <Link to={`/positions/${t.id}`} className="btn sheet-cta">Full trade details</Link>
    </>
  );
}
