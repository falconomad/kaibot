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
import { TONE_ICON } from "../lib/toneicons";
import type { Tone } from "../components/Tiles";
import { ListCard, ListLoading, ListRow, SectionHead } from "../components/Cards";
import { Change, FLASK, Flask, FoldRow, PaidNow, StockRow } from "../components/StockParts";
import "./positions.css";
import { RULE_WHAT } from "../lib/rulewhat";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, memo, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BookChecks } from "../components/Book";
import { PortfolioSeg } from "../components/SegLinks";
import { Tick } from "../components/Tick";
import { Sheet } from "../components/Sheet";
import { PRICE_SOURCE } from "../lib/ownernotes";
import { useRunCtx } from "../components/Shell";
import { Empty, ErrorState } from "../components/States";
import { StockBadge } from "../components/StockBadge";
import { companyName } from "../lib/companies";
import { StockSummary } from "../components/StockSummary";
import { PriceChartBlock } from "../components/PriceChart";
import { api, type Trade } from "../lib/api";
import { type Book, type LiveMark, holdingView } from "../lib/book";
import { exitText, ruleName } from "../lib/explain";
import { type Experiment, experimentTag, findExperiment } from "../lib/experiment";
import { experimentView } from "../lib/experimentwords";
import { clock, dateEt, money, pct, px, R, shares, signedMoney, day } from "../lib/fmt";
import { type Sold, lineText, readingsAsOf, soldPct, sellWhen } from "../lib/multiday";
import { type Unfilled } from "../lib/unfilled";
import { DayChange} from "../components/Marks";
import { ExtendedPot} from "../components/Extended";
import { FreshNote } from "../components/Fresh";
import { carryHoldText} from "../lib/plantoday";
import { OWN_EXITS, OWN_EXITS_MORE, type HoldingRow, type SortDir, type SortKey, nearestSell, sectorName, sellShort, sellsLine, sortRows, totals, weightText } from "../lib/holdings";
import { useLayout } from "../lib/useLayout";
import { DAY_STOPS, noTrades, cashLine, ruleAndPrices, soldLine, soldNewest, type NextOrder, type Open, PHONE_SORTS, type PhoneSort, SOLD_PAGE, TRADES_PAGE, holdingFacts, nextClose, openKey, openRowWords, pagerText, pctOf, phoneOrder, secOf, dayListHidden, stopWords } from "../lib/portfolioview";
import { HOLDING_STOP } from "../lib/stopfacts";
import { byDay, closedDay, closedWhy, experimentNotes, paidAndNow, stockName, worthWords } from "../lib/portfolioview";
import { usePortfolio } from "../lib/usePortfolio";

const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");
export function Positions() {
  const { run, overview, stops } = useRunCtx();
  const layout = useLayout();
  // page map v6 (#1600): Open and Closed are segments of Portfolio with their own address (/positions?show=closed)
  const [params] = useSearchParams();
  const tab: "open" | "closed" = params.get("show") === "closed" ? "closed" : "open";
  const [page, setPage] = useState(0);
  const [sheet, setSheet] = useState<Open | Trade | null>(null);
  // S7-19 (#1659): the phone rows' order (the desktop table sorts by its own column headers)
  const [order, setOrder] = useState<PhoneSort>("value");
  const [picked, setOnly] = useState<string | null>(null);
  const { book, b, mk, ext, closed, exps, current, soldQ, sold, soldLimit, moreSold, line, today, unmatched, hold, notes, orders, exits, booksAgree, open, from,
    invested, pot, multiRule, expHeld, closedRows, showClosed, countKnown, count, held, bought, more, soldNote, none, fresh, markNow, sectorLimit, limits } = usePortfolio(run, overview, tab, page);
  const only = picked === null || picked === "cash" || open.some((o) => inFilter(picked, secOf(o))) || bought.some((o) => inFilter(picked, o.sector)) ? picked : null; // a sector that left the book filters nothing (R41-PHONE-1)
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
  // R40-PHONE-2: the sheet shows the holding as it is now; once it is gone from the book there is nothing left to show
  const fresh1 = sheet && !("id" in sheet) ? open.find((o) => openKey(o) === openKey(sheet)) : null, shown = sheet && !("id" in sheet) ? fresh1 ?? (b ? null : sheet) : sheet;
  useEffect(() => { if (sheet && !shown) setSheet(null); }, [sheet, shown]);
  const sheetNav = at < 0 || shownOpen.length < 2 ? undefined : {
    prev: at > 0 ? () => setSheet(shownOpen[at - 1]) : null, next: at < shownOpen.length - 1 ? () => setSheet(shownOpen[at + 1]) : null,
    prevLabel: at > 0 ? `Previous: ${shownOpen[at - 1].symbol}` : "Previous", nextLabel: at < shownOpen.length - 1 ? `Next: ${shownOpen[at + 1].symbol}` : "Next" };
  // owner, 22 Dec 2026: the pot as a ring. Only of a pot and a book that were read: all cash is a ring too, day one is none
  const ring = !showClosed && countKnown && pot !== null && pot > 0
    ? <PotRing stocks={[...open.map((o) => ({ symbol: o.symbol, value: o.value, sector: secOf(o) })), ...bought]} cash={Math.max(0, pot - invested)} pot={pot} limit={sectorLimit} note={limits} only={only} onOnly={setOnly} /> : null;
  const list = open.length ? (
            <>
            {/* #1324: from 761 px a table (pos-table); phones keep the rows (pos-rows) */}
            {/* P7-15 (#1678): only the layout this width shows is drawn (lib/useLayout) */}
            {only === "cash" && pot !== null && <p className="muted num">{cashLine(pot - invested)}</p>}
            {layout !== "phone" && <HoldingsTable prices={stops?.prices} rows={tableRows.filter((r) => inFilter(only, open.find((o) => openKey(o) === r.key) ? secOf(open.find((o) => openKey(o) === r.key)!) : null))} pot={pot} invested={invested} more={only === null ? more : null} multiRule={multiRule} onOpen={openSheet} />}
            {/* S7-19 (#1655): phones sort the rows by value, today's change or the result since bought */}
            {layout !== "wide" && <div className="phone-only pos-list"><div className="lc-head"><h2 id="stocks-h">Stocks</h2>
              {open.length > 1 && <label className="pos-sort"><span className="sr-only">Sort by</span>
                <select value={order} onChange={(e) => setOrder(e.target.value as PhoneSort)}>{PHONE_SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                <svg className="lc-ic" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9 L12 15 L18 9" /></svg></label>}</div>
            {shownOpen.length > 0 && <ListCard label={!multiRule && expHeld ? `Open now · ${ruleName(expHeld.strategy)}: ${experimentTag(expHeld)}` : "Open now"}>
              {shownOpen.map((o) => {
                const key = openKey(o);
                const w = openRowWords(o, { b, multiRule, exps, current, ext, today });
                return <OpenRow key={key} rowKey={key} symbol={o.symbol} sub={w.sub} exp={w.exp} tag={w.tag} value={o.value} gain={o.gain} ext={w.ext ?? (o.kind === "book" && (ext.state !== "hidden" || ext.waiting) ? "\u00a0" : null)}
                  day={o.kind === "book" ? o.day : undefined} note={o.kind === "book" ? o.note : null} book={o.kind === "book"} waiting={mk.waiting} from={from} onOpen={openSheet} />;
              })}
            </ListCard>}</div>}
            </>
          ) : book.isPending && run.kind === "paper" ? <ListLoading rows={5} label="Loading the holdings" /> : book.isError ? null : (
            <Empty>{none.title === "Holdings" ? "" : `${none.title}. `}{none.line}</Empty>
          );
  return (
    <>
      <section aria-labelledby="pos-h" className="pos-head">
        <h1 id="pos-h" className="page-title">Portfolio</h1>
        {/* #359: no count while the book loads or failed (a "0 open" there reads as data); a space keeps the line's height */}
        <p className="muted num" style={{ margin: 0 }}>{countKnown ? <>{count}{held ? <> · <Tick value={invested} from={from} className="tk-in">{money(invested)}</Tick> invested</> : ""}
          </> : "\u00a0"}</p>
        {/* the tabs stand in the same place on all three pages; what can come and go is under them */}
        <PortfolioSeg at={showClosed ? "closed" : "open"} />
        <RunBadges run={run} />
        {soldNote && <p className="muted" style={{ margin: 0 }}>{soldNote}</p>}
        {open.some((o) => o.kind === "book") && <FreshNote f={fresh} what="Holdings" />}
        {!showClosed && open.some((o) => o.kind === "book") && <ExtendedPot v={ext} />}
        {line && <p className={`muted num ${line.ended ? "loss" : ""}`} style={{ margin: 0 }} title={`peak ${money(line.peak)}, now ${money(line.equity)}`}>{lineText(line)}</p>}
        {layout !== "wide" && ring}
      </section>

      {!showClosed && (
        <>
          {/* S7-8 (#1648): the experiment is said once, on Home and Rule; here the header's PAPER pill opens it */}
          {book.isError && <ErrorState compact what="The stocks in the pot" error={book.error} retry={() => book.refetch()} />}
          {/* desktop: the ring with its chips beside it, the table under them at the full width */}
          {layout === "wide" && ring}
          {list}
          {/* S7-19 / S7-21 (#1655, #1679): what is wrong with the book's checks comes after the holdings, so the rows
              start on the first screen of a phone and the table near the top on a desktop */}
          {b?.session && b.positions.length > 0 && <BookChecks b={b} exits={exits} agree={booksAgree} />}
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

      {showClosed && (closed.isPending ? <ListLoading rows={6} label="Loading the trades" /> : closed.isError ? <ErrorState compact what="Trades" error={closed.error} retry={() => closed.refetch()} /> : (
        <>
          {soldQ.isError && !sold.length && <ErrorState compact what="The sold stocks" error={soldQ.error} retry={() => soldQ.refetch()} />}
          {sold.length > 0 && <SoldList sold={sold} exps={exps} more={sold.length >= soldLimit} loading={soldQ.isFetching && soldQ.isPlaceholderData}
            failed={soldQ.isError} onMore={moreSold} />}
          {/* W4-07 (#1221): the multi-day rule books no trade rows; with closed positions above and no trade rows, the
              empty day-trade list and its "0 total" pager are not shown under them */}
          {dayListHidden(closedRows.length, closed.data.total - (closed.data.rows.length - closedRows.length), page, sold.length) ? null : <>
          {closedRows.length ? (<>
            {sold.length > 0 && <h2 className="section-h">Trades</h2>}
            {byDay(closedRows, closedDay).map((d) => (
              <section key={d.day} aria-label={`Closed ${d.day}`} className="pos-day"><SectionHead count={`${d.rows.length} ${run.kind === "replay" ? "in all" : "closed"}`}>{d.day}</SectionHead>
                <ListCard label={`Trades of ${d.day}`}>{d.rows.map((t) => { const x = findExperiment(t.strategy, exps); return (
                  <StockRow key={t.id} symbol={t.symbol} name={stockName(t.symbol)} onPress={() => setSheet(t)} sub={<>{ruleName(t.strategy)}{x && <Flask text={experimentTag(x)} />} · {closedWhy(t)}</>}
                    end={<><Change v={t.pnl_usd}>{signedMoney(t.pnl_usd)}</Change><small>{R(t.pnl_usd, t.risk_usd)}</small></>} />); })}</ListCard></section>))}
            <ExpNotes notes={experimentNotes(closedRows.map((t) => t.strategy), exps)} /></>
          ) : run.kind === "paper" && soldQ.isPending ? <ListLoading rows={6} label="Loading the trades" /> : soldNote || (soldQ.isError && !sold.length) ? null : <Empty>{noTrades(run)}</Empty>}
          {(page > 0 || closed.data.total > TRADES_PAGE) && <nav aria-label="Pages" className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>Newer</button>
            <span className="num muted" aria-live="polite">{pagerText(closedRows.length === closed.data.rows.length, closed.data.total, page)}</span>
            <button disabled={(page + 1) * TRADES_PAGE >= closed.data.total} onClick={() => setPage(page + 1)}>Older</button>
          </nav>}
          </>}
        </>
      ))}

      <Sheet side hold="tall" open={shown !== null} onClose={() => setSheet(null)} title={shown ? <span className="sheet-stock"><StockBadge symbol={shown.symbol} size={44} /><span>{stockName(shown.symbol)}<small>{shown.symbol} · {"id" in shown ? ruleName(shown.strategy) : shown.kind === "book" ? ruleName(shown.p.rule) : shares(shown.p.qty)}</small></span></span> : ""} nav={sheetNav}>
        {/* a key each: the next stock's price is not this one's price moving (Tick would mark it as up or down) */}
        {shown && ("id" in shown ? <ClosedSheet key={shown.id} t={shown} exp={findExperiment(shown.strategy, exps)} />
          : shown.kind === "day" ? <DaySheet key={shown.symbol} o={shown} exps={exps} />
          : <BookSheet key={shown.symbol} o={shown} b={b!} exp={findExperiment(shown.p.rule, exps)} exits={exits} prices={stops?.prices} live={markNow(shown.symbol)} />)}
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
 *  aria-sort), a total row equal to the header's invested amount, and a cash row. A row opens the
 *  same sheet as a phone row. */
function HoldingsTable({ rows, pot, invested, more, multiRule, prices, onOpen }: { /** the rule also sells at a price of its own */ prices?: boolean; /** what was bought since the last close: it has no row yet (R5-APP-1) */ more: { value: number; gain: number } | null; rows: HoldingRow[]; pot: number | null; /** of all holdings, whatever the filter shows */ invested: number; multiRule: boolean; onOpen: (key: string) => void }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: SortDir }>({ key: "weight", dir: "descending" });
  const list = sortRows(rows, sort.key, sort.dir);
  const t0 = totals(rows, pot, invested), value = t0.value + (more?.value ?? 0);
  const t = more ? { ...t0, value, weight: pot ? value / pot : null, gain: (t0.gain ?? 0) + more.gain } : t0;
  const press = (key: SortKey) => setSort((s) => ({ key, dir: s.key === key ? (s.dir === "descending" ? "ascending" : "descending") : key === "stock" ? "ascending" : "descending" }));
  return (
    <div className="pos-table-wrap">
      <table className="list pos-table" aria-label="Open positions">
        <thead><tr>{COLS.map((c) => (
          <th key={c.label} className={c.num ? "r" : undefined} title={!c.key && prices ? `Or ${OWN_EXITS}` : undefined} aria-sort={c.key && sort.key === c.key ? sort.dir : undefined} scope="col">
            {c.key ? <button type="button" className="th-sort" onClick={() => press(c.key!)}>{c.label}<span aria-hidden="true">{sort.key === c.key ? (sort.dir === "descending" ? " ▾" : " ▴") : ""}</span></button> : prices ? "Sells when (by its place and trend)" : c.label}
          </th>))}</tr></thead>
        <tbody>
          {list.map((r) => (
            <tr key={r.key}>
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
          {more && <tr><th scope="row">Bought since the last close</th><td className="r num">{weightText(pot ? more.value / pot : null)}</td><td className="r num">{money(more.value)}</td>
            <td className="r num"><b className={tone(more.gain)}>{signedMoney(more.gain)}</b></td><td /><td /><td /></tr>}
          <tr><th scope="row">Total</th><td className="r num">{weightText(t.weight)}</td><td className="r num"><b>{money(t.value)}</b></td>
            <td className="r num">{t.gain === null ? "—" : <b className={tone(t.gain)}>{signedMoney(t.gain)}</b>}</td><td /><td /><td /></tr>
          {t.cash !== null && <tr><th scope="row">Cash</th><td className="r num">{weightText(t.cashWeight)}</td><td className="r num">{money(t.cash)}</td><td /><td /><td /><td /></tr>}
        </tfoot>
      </table>
    </div>
  );
}

/** The experiment as a row that opens in place: its limits, and what it is. */
const ExperimentRow = ({ e }: { e: Experiment }) => { const v = experimentView(e); return <FoldRow icon={FLASK} tone="violet" title="Paper experiment" sub={v.text}><p>{v.tip}</p>{(v.cap || v.stop) && <p className="muted">{[v.cap, v.stop].filter(Boolean).join(" · ")}</p>}</FoldRow>; };
/** Said once under a list whose rows carry the flask. */
const ExpNotes = ({ notes }: { notes: string[] }) => <>{notes.map((n) => <p key={n} className="sp-note"><Flask />{n}</p>)}</>;

/** One open row. Memoised on its figures and words (all primitives, and a stable `onOpen`): a streamed price
 *  re-renders only the rows whose figures moved, never the whole list. */
const OpenRow = memo(function OpenRow({ rowKey, symbol, sub, exp, tag, value, gain, day, book, waiting, from, onOpen, ext = null, note = null }: { rowKey: string; symbol: string;
  /** #1070: the extended-hours line ("After hours · 18:42 ET: $161.20 (+0.36%)"), apart from the booked figures */ ext?: string | null;
  sub: string; exp: string | null; tag: string | null; value: number; gain: number | null; day?: number | null; book: boolean; waiting: boolean; from: string;
  /** W6-5 (#1579): the price's age when it is not live */ note?: string | null;
  onOpen: (key: string) => void }) {
  return (
    <StockRow symbol={symbol} name={stockName(symbol)} onPress={() => onOpen(rowKey)} sub={<>{sub}{book && exp && <Flask text={exp} />}</>}
      more={(ext || (book && tag)) ? <>{ext && <span className="sp-more num">{ext}</span>}{book && tag && <span className="sp-row-tag">{tag}</span>}</> : null}
      end={<><b><Tick value={value} from={from}>{money(value)}</Tick></b>{gain !== null && <Change v={gain} from={from}>{signedMoney(gain)}</Change>}{book && <DayChange pct={day} waiting={waiting} note={note} />}</>} />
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

function Worth({ value, gain, base, from, label }: { value: number; gain: number | null; base: number; from?: string; label: string }) {
  return <p className="sp-worth num" style={{ margin: 0 }}><small>{label}</small><span><b><Tick value={value} from={from}>{money(value)}</Tick></b>{gain !== null && <Change v={gain} from={from}>{signedMoney(gain)} · {pctOf(gain, base)}</Change>}</span></p>;
}
/** A fact as a row: its name at the left, its value at the right. */
const FactRow = ({ icon, tone: t, k, sub, children }: { icon: string; tone: Tone; k: string; sub?: ReactNode; children: ReactNode }) => <ListRow icon={icon} tone={t} title={k} sub={sub} end={<span className="sp-value num">{children}</span>} />;

/** A day position: where the price is between stop and target, what it costs if the stop is hit, the rule. */
function DaySheet({ o, exps }: { o: Extract<Open, { kind: "day" }>; exps: Experiment[] }) {
  const { p } = o;
  const t = useQuery({ queryKey: ["trade", String(p.trade_id)], queryFn: () => api.trade(p.trade_id) });
  const rule = t.data?.trade.strategy;
  const now = p.last ?? p.fill ?? p.stop;
  return (
    <div className="sp-stack">
      <Worth value={o.value} gain={o.gain} base={(p.fill ?? now) * p.qty} label={p.last === null ? "Worth at the price paid" : "Worth now"} />
      <div className="lc sp-card"><Bar stop={p.stop} now={now} target={p.target} /><span className="muted">{DAY_STOPS}</span></div>
      <ListCard>
        <FactRow icon={TONE_ICON.buy} tone="blue" k="Bought" sub={t.data ? `${dateEt(t.data.trade.entry_ts)} ${clock(t.data.trade.entry_ts)}` : undefined}>{px(p.fill)}</FactRow>
        <FactRow icon={TONE_ICON.stocks} tone="violet" k="Shares">{shares(p.qty)}</FactRow>
        {p.fill !== null && <FactRow icon="safety" tone="red" k="If it hits the stop"><span className="loss">{signedMoney((p.stop - p.fill) * p.qty)}</span></FactRow>}
        {rule && <ListRow icon="sliders" tone="cyan" title={ruleName(rule)} sub={RULE_WHAT[rule] ? `It ${RULE_WHAT[rule]}` : undefined} />}
        {rule && findExperiment(rule, exps) && <ExperimentRow e={findExperiment(rule, exps)!} />}
        <ListRow icon="trend" tone="blue" title="Full trade details" sub="The prices, the checks, the fills" to={`/positions/${p.trade_id}`} />
      </ListCard>
      <StockSummary symbol={o.symbol} hideEmpty />
    </div>
  );
}

/** A multi-day holding (the former Holdings page's detail). With `live` (the paper account's price now, lib/marks.ts)
 *  every figure is at that price and the day's change is shown; without it, at the close mark. */
export function BookSheet({ o, b, exp, exits, prices, live }: { o: Pick<Extract<Open, { kind: "book" }>, "symbol" | "p">; b: Book; exp: Experiment | null;
  exits?: Record<string, string>; /** the rule also sells at a price of its own */ prices?: boolean; live?: LiveMark | null }) {
  const { p } = o;
  const v = holdingView(p, b, live);
  const stop = stopWords(p, v.stopBelowPct, exits, prices), more = holdingFacts(p, v);
  const rs = sellWhen(p.sellWhen), near = nearestSell(p.sellWhen);
  return (
    <div className="sp-stack">
      {/* S7-20 (#1656): first what the owner looks for (the value and its result, the price paid and now, the chart); the
          rest one tap away */}
      <Worth value={v.value} gain={v.gain} base={p.qty * p.avgCost} from={live ? "live" : "close"} label={worthWords(!!live, v.note)} />
      <div className="lc sp-card">
        <PaidNow at={paidAndNow(p.avgCost, live ? v.price : p.mark)} paid={px(p.avgCost)} now={live ? <Tick value={v.price}>{px(v.price)}</Tick> : `${px(p.mark)}${p.priced ? "" : " (last known)"}`} nowLabel={live ? "Price now" : "At the close"} />
        {/* #1331: the stock's 90-day price with its 100-day average and the buy (kb_price_history, #1354) */}
        <PriceChartBlock symbol={o.symbol} mark={p.opened ? { session: p.opened, price: p.avgCost } : null} />
      </div>
      <ListCard>
        <FactRow icon={TONE_ICON.stocks} tone="violet" k="Shares">{shares(p.qty)}</FactRow>
        {live && v.day !== null && v.dayPct !== null && <FactRow icon="gauge" tone="blue" k="Today"><Tick value={v.day} className={tone(v.day)}>{signedMoney(v.day)} · {pct(v.dayPct)}</Tick></FactRow>}
        {/* a stop that is not in place is never folded away */}
        {!stop.folded && <ListRow icon="warn" tone={stop.bad ? "red" : "amber"} title={HOLDING_STOP} sub={<span className={stop.bad ? "loss" : undefined}>{stop.text}</span>} />}
        {(rs.length > 0 || prices) && <FoldRow icon="out" tone="amber" title="Sells when" sub={sellsLine(near, prices)}>
          {/* W4-08 (#1223): these are the readings of one decision, dated, not of now */}
          {readingsAsOf(rs) && <p className="muted" data-note="readings-as-of">{readingsAsOf(rs)}</p>}
          <ul className="sell-when">{rs.map((r) => <li key={r.code} className={r.met ? "met" : ""}>{r.met && <b>Met: sells at the next close. </b>}{r.text}</li>)}{prices && <li>{OWN_EXITS_MORE}</li>}</ul></FoldRow>}
        {exp && <ExperimentRow e={exp} />}
        <FoldRow icon="list" tone="blue" title="More about the holding" sub="Sector, weight, how it leaves">
          <div className="kv">
            <span>Held</span><span /><span className="v">{more.held}</span>
            <span>Weight</span><span /><span className="v">{more.weight}</span>
            <span>Sector</span><span /><span className="v">{more.sector}</span>
            {stop.folded && <><span>{HOLDING_STOP}</span><span /><span className="v">{stop.text}</span></>}
            {more.dividends && <><span>Dividends</span><span /><span className="v">{more.dividends}</span></>}
          </div>
          {RULE_WHAT[p.rule] && <p className="muted">{ruleAndPrices(p.rule, !!live)}</p>}
          {/* N12 (#724): a tick is not the engine's view; the stop line reads confirmed closes */}
          <p className="muted price-source" style={{ fontSize: "var(--t-sm)" }}>{PRICE_SOURCE}</p>
        </FoldRow>
        {/* #1333 e: the stock's own rows in Activity */}
        <ListRow icon={TONE_ICON.doc} tone="cyan" title={`Orders for ${o.symbol}`} sub="Every buy and sell" to={`/activity?symbol=${encodeURIComponent(o.symbol)}`} />
      </ListCard>
      <StockSummary symbol={o.symbol} hideEmpty />
    </div>
  );
}

/** #229 item 2: what the multi-day rule sends at the next close, and where each order stands (lib/portfolioview.ts). */
function NextClose({ orders, extra, today }: { orders: NextOrder[]; extra: Unfilled[]; today: string }) {
  const n = nextClose(orders, extra, today), id = "nc-h";
  return (
    <section aria-labelledby={id} className="pos-day">
      <SectionHead id={id}>{n.title}</SectionHead>
      <ListCard>{n.rows.map((r) => (
        <ListRow key={r.key} lead={<StockBadge symbol={r.symbol} size={40} />} title={r.symbol} sub={r.line} end={<span className={`nc-state ${r.tone}`}>{r.tag}</span>} />))}</ListCard>
    </section>
  );
}

/** #229 item 4: the multi-day book's sold holdings, newest first (the Sold tab of the boards, under Closed). W6-24:
 *  with `more`, the list may hold older ones: it says it shows the newest and offers "Show more". */
export function SoldList({ sold, exps = [], more = false, loading = false, failed = false, onMore }: { sold: Sold[]; exps?: Experiment[]; more?: boolean; loading?: boolean;
  failed?: boolean; onMore?: () => void }) {
  const many = new Set(sold.map((x) => x.rule)).size > 1;
  return (
    <section aria-label="Sold from the pot" className="pos-days">
      {byDay(sold, (x) => day(x.closed)).map((d) => (
        <section key={d.day} className="pos-day"><SectionHead count={`${d.rows.length} sold`}>{d.day}</SectionHead>
          <ListCard label={`Sold from the pot, ${d.day}`}>{d.rows.map((x) => { const e = findExperiment(x.rule, exps); return (
            <StockRow key={`${x.rule}-${x.symbol}-${x.closed}`} symbol={x.symbol} name={stockName(x.symbol)}
              sub={<span className="sp-one two">{x.symbol}{many ? ` · ${ruleName(x.rule)}` : ""}{e && <Flask text={experimentTag(e)} />} · {soldLine(x)}</span>}
              end={<>{x.pnl === null ? <b>—</b> : <Change v={x.pnl}>{signedMoney(x.pnl)}</Change>}{soldPct(x) !== null && <small>{pct(soldPct(x)!, 1)}</small>}</>} />); })}</ListCard></section>))}
      <ExpNotes notes={experimentNotes(sold.map((x) => x.rule), exps)} />
      {more && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>{soldNewest(sold.length)}</p>}
      {more && onMore && <div><button type="button" className="full-sm" disabled={loading} onClick={onMore}>{loading ? "Loading…" : `Show ${SOLD_PAGE} more`}</button>
        {failed && <span className="loss" role="alert" style={{ marginLeft: "var(--sp-2)", fontSize: "var(--t-sm)" }}>Couldn't load more. Try again.</span>}</div>}
    </section>
  );
}

function ClosedSheet({ t, exp }: { t: Trade; exp: Experiment | null }) {
  return (
    <div className="sp-stack">
      <p className="sp-worth num" style={{ margin: 0 }}><small>Result</small><span><b className={tone(t.pnl_usd)}>{signedMoney(t.pnl_usd)}</b><span className="muted">{R(t.pnl_usd, t.risk_usd)}</span></span></p>
      <ListCard>
        <FactRow icon={TONE_ICON.buy} tone="blue" k="Bought" sub={`${dateEt(t.entry_ts)} ${clock(t.entry_ts)}`}>{px(t.entry_px)}</FactRow>
        <FactRow icon="out" tone="violet" k="Sold" sub={t.exit_ts ? `${dateEt(t.exit_ts)} ${clock(t.exit_ts)}` : undefined}>{t.exit_ts ? px(t.exit_px) : "still open"}</FactRow>
        <FactRow icon={TONE_ICON.stocks} tone="violet" k="Shares">{shares(t.qty)}</FactRow>
        <ListRow icon="clock" tone="amber" title="Why it closed" sub={exitText(t.exit_reason)} />
        {t.verdict && <FactRow icon="eye" tone="cyan" k="News check">{t.verdict}</FactRow>}
        {exp && <ExperimentRow e={exp} />}
        <ListRow icon="trend" tone="blue" title="Full trade details" sub="The prices, the checks, the fills" to={`/positions/${t.id}`} />
      </ListCard>
      <StockSummary symbol={t.symbol} hideEmpty />
    </div>
  );
}
