// v4 Positions (docs/design/mobile_first_v4.md, "Positions" and "Bottom sheet (position)"): what Kaibot holds now,
// and what it held. Open: the day's positions (the ledger) and the multi-day book (kb_book, folded in from the old
// Holdings page) as rows: name, one plain line, one number. Closed: the run's closed trades. A tap opens the position
// sheet; the full trade page is one more tap. No table scrolls sideways.
// Stakeholder, 19 Nov 2026: while the market is open and the paper account holds exactly the book, a multi-day holding's
// value, gain and change today are at the account's price now (lib/marks.ts); otherwise at its close mark, and the
// line under the count says which.
import { RunBadges } from "../profiles/RunBadges";
import { PotRing } from "../components/PotRing";
import { inFilter } from "../lib/ring";
import { Fact } from "../components/Tone";
import "./positions.css";
import { RULE_WHAT } from "../lib/rulewhat";
import { useQuery } from "@tanstack/react-query";
import { memo, useCallback, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookChecks } from "../components/Book";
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
import { api, type Trade } from "../lib/api";
import { type Book, type LiveMark, holdingView } from "../lib/book";
import { exitText, ruleName } from "../lib/explain";
import { type Experiment, experimentTag, experimentView, findExperiment } from "../lib/experiment";
import { clock, dateEt, money, pct, px, R, shares, signedMoney } from "../lib/fmt";
import { type Sold, lineText, readingsAsOf, soldPct, sellWhen } from "../lib/multiday";
import { type Unfilled} from "../lib/engineevents";
import { DayChange} from "../components/Marks";
import { ExtendedPot} from "../components/Extended";
import { FreshNote } from "../components/Fresh";
import { carryHoldText} from "../lib/plantoday";
import { type HoldingRow, type SortDir, type SortKey, nearestSell, sectorName, sellShort, sortRows, totals, weightText } from "../lib/holdings";
import { BOOK_LEVELS } from "../lib/model";
import { useLayout } from "../lib/useLayout";
import { DAY_STOPS, NO_TRADES, cashLine, closedLine, ruleAndPrices, soldLine, soldNewest, type NextOrder, type Open, PHONE_SORTS, type PhoneSort, SOLD_PAGE, TRADES_PAGE, countWords, holdingFacts, nextClose, openKey, openRowWords, pagerText, pctOf, phoneOrder, secOf, shareWords, dayListHidden, stopWords } from "../lib/portfolioview";
import { HOLDING_STOP } from "../lib/stopfacts";
import { usePortfolio } from "../lib/usePortfolio";

const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");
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
  const { paper, book, b, mk, ext, closed, exps, current, soldQ, sold, soldLimit, moreSold, line, today, unmatched, hold, notes, orders, exits, open, from,
    invested, pot, multiRule, expHeld, closedRows, showClosed, countKnown, none, fresh, markNow } = usePortfolio(run, overview, tab, page);
  const openRef = useRef(open);
  openRef.current = open;
  const openSheet = useCallback((key: string) => { const o = openRef.current.find((x) => openKey(x) === key); if (o) setSheet(o); }, []);
  const tableRows: HoldingRow[] = open.map((o) => {
    if (o.kind === "day") return { key: openKey(o), symbol: o.symbol, rule: null, value: o.value, weight: pot ? o.value / pot : null, gain: o.gain,
      gainPct: o.gain !== null && o.p.fill ? (o.gain / (o.p.fill * o.p.qty)) * 100 : null, day: null, days: null, sector: null, sells: null };
    const v = holdingView(o.p, b!, markNow(o.symbol));
    return { key: openKey(o), symbol: o.symbol, rule: o.p.rule, value: o.value, weight: pot ? o.value / pot : null, gain: o.gain, gainPct: v.gainPct,
      day: o.day ?? null, days: v.days, sector: sectorName(o.p.sector), sells: nearestSell(o.p.sellWhen) };
  });
  // S7-20 (#1656): the stock sheet goes to the previous or next holding, in the order the rows are shown, without closing
  // colour v6 (#1947): the ring's filter: one sector (or cash) at a time, the list follows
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
            {only === "cash" && pot !== null && <p className="muted num">{cashLine(pot - invested)}</p>}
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
                const w = openRowWords(o, { b, multiRule, exps, current, ext });
                return <OpenRow key={key} rowKey={key} symbol={o.symbol} sub={w.sub} exp={w.exp} tag={w.tag} value={o.value} gain={o.gain} ext={w.ext}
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
        <p className="muted num" style={{ margin: 0 }}>{countKnown ? <>{countWords(open.length, paper)}{open.length ? <> · <Tick value={invested} from={from}>{money(invested)}</Tick> invested</> : ""}
          {shareWords(open.length, invested, pot)}</> : "\u00a0"}</p>
        <RunBadges run={run} />
        {open.some((o) => o.kind === "book") && <FreshNote f={fresh} what="Holdings" />}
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
          {(orders.length > 0 || unmatched.length > 0) && <NextClose orders={orders} extra={unmatched} today={today} />}
        </>
      )}

      {showClosed && (closed.isPending ? <Skeleton /> : closed.isError ? <ErrorState compact what="Trades" error={closed.error} retry={() => closed.refetch()} /> : (
        <>
          {sold.length > 0 && <SoldList sold={sold} more={sold.length >= soldLimit} loading={soldQ.isFetching && soldQ.isPlaceholderData}
            failed={soldQ.isError} onMore={moreSold} />}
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
                      <span className="muted">{closedLine(t)}</span>
                      {(() => { const x = findExperiment(t.strategy, exps); return x && <ExpTag text={experimentTag(x)} />; })()}</span>
                    <span className="row-end num"><b className={tone(t.pnl_usd)}>{signedMoney(t.pnl_usd)}</b><span className="muted">{R(t.pnl_usd, t.risk_usd)}</span></span>
                  </button>
                </li>
              ))}
            </ul>
          ) : <Empty>{NO_TRADES}</Empty>}
          <nav aria-label="Pages" className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>Newer</button>
            <span className="num muted" aria-live="polite">{pagerText(closedRows.length === closed.data.rows.length, closed.data.total, page)}</span>
            <button disabled={(page + 1) * TRADES_PAGE >= closed.data.total} onClick={() => setPage(page + 1)}>Older</button>
          </nav>
          </>}
        </>
      ))}

      <Sheet side open={sheet !== null} onClose={() => setSheet(null)} title={sheet ? <span className="sheet-stock"><StockBadge symbol={sheet.symbol} size={40} />{sheet.symbol}</span> : ""} nav={sheetNav}>
        {sheet && ("id" in sheet ? <ClosedSheet t={sheet} exp={findExperiment(sheet.strategy, exps)} />
          : sheet.kind === "day" ? <DaySheet o={sheet} exps={exps} />
          : <BookSheet o={sheet} b={b!} exp={findExperiment(sheet.p.rule, exps)} exits={exits} live={markNow(sheet.symbol)} />)}
      </Sheet>
    </>
  );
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
      <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{DAY_STOPS}</p>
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
  const stop = stopWords(p, v.stopBelowPct, exits), more = holdingFacts(p, v);
  const stopRow = <><span>{HOLDING_STOP}</span><span /><span className={`v ${stop.bad ? "loss" : ""}`}>{stop.text}</span></>;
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
        {!stop.folded && <div className="fact kv">{stopRow}</div>}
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
          <span>Held</span><span /><span className="v">{more.held}</span>
          <span>Weight</span><span /><span className="v">{more.weight}</span>
          <span>Sector</span><span /><span className="v">{more.sector}</span>
          {stop.folded && stopRow}
          {more.dividends && <><span>Dividends</span><span /><span className="v">{more.dividends}</span></>}
        </div>
        {RULE_WHAT[p.rule] && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{ruleAndPrices(p.rule, !!live)}</p>}
        {/* N12 (#724): a tick is not the engine's view; the stop line reads confirmed closes */}
        <p className="muted price-source" style={{ fontSize: "var(--t-sm)" }}>{PRICE_SOURCE}</p>
        <StockSummary symbol={o.symbol} hideEmpty />
      </Accordion>
      {/* #1333 e: the stock's own rows in Activity */}
      <Link to={`/activity?symbol=${encodeURIComponent(o.symbol)}`} className="btn sheet-cta">Orders for {o.symbol}</Link>
    </>
  );
}

/** #229 item 2: what the multi-day rule sends at the next close, and where each order stands (lib/portfolioview.ts). */
function NextClose({ orders, extra, today }: { orders: NextOrder[]; extra: Unfilled[]; today: string }) {
  const n = nextClose(orders, extra, today), id = "nc-h";
  return (
    <section className="card next-close" aria-labelledby={id}>
      <h2 id={id} className="section-h" style={{ margin: 0 }}>{n.title}</h2>
      <ul className="nc-list">{n.rows.map((r) => (
        <li key={r.key}>
          <StockBadge symbol={r.symbol} size={40} />
          <span className="nc-mid"><b>{r.symbol}</b><span className="muted">{r.line}</span></span>
          <span className={`nc-state ${r.tone}`}>{r.tag}</span>
        </li>
      ))}</ul>
    </section>
  );
}

/** #229 item 4: the multi-day book's sold holdings, newest first (the Sold tab of the boards, under Closed). W6-24:
 *  with `more`, the list may hold older ones: it says it shows the newest and offers "Show more". */
export function SoldList({ sold, more = false, loading = false, failed = false, onMore }: { sold: Sold[]; more?: boolean; loading?: boolean;
  failed?: boolean; onMore?: () => void }) {
  return (
    <ul className="rows" aria-label="Sold from the pot">
      <li><h2 className="day-head">Sold from the pot</h2>
        {more && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0, padding: "0 var(--sp-4) var(--sp-2)" }}>{soldNewest(sold.length)}</p>}</li>
      {sold.map((x) => (
        <li key={`${x.rule}-${x.symbol}-${x.closed}`}><div className="row">
          <StockBadge symbol={x.symbol} size={44} />
          {/* #1333 a: the result in $ and %, then the date, then why; the share count only in the line */}
          <span className="row-mid"><b>{x.symbol}</b>
            <span className="muted">{soldLine(x)}</span></span>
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
