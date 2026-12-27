// Portfolio, the web's page (pages/Positions.tsx) at a phone's width: what is held now and what was held. The data, the
// order and the words come from lib/usePortfolio.ts and lib/portfolioview.ts. A tap opens the stock's sheet.
import { useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { memo, useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { findExperiment, experimentTag } from "@kaibot/shared/experiment";
import { exitText, ruleName } from "@kaibot/shared/explain";
import { R, money, pct, shares, signedMoney } from "@kaibot/shared/fmt";
import { lineText } from "@kaibot/shared/multiday";
import { carryHoldText } from "@kaibot/shared/plantoday";
import { noTrades, type Open, PHONE_SORTS, type PhoneSort, TRADES_PAGE, byDay, cashLine, closedDay, closedWhy, experimentNotes, dayListHidden, openKey, openRowWords, pagerText, phoneOrder, secOf, stockName } from "@kaibot/shared/portfolioview";
import type { Run, Trade } from "@kaibot/shared/types";
import { inFilter } from "@kaibot/shared/ring";
import { usePortfolio } from "@kaibot/shared/usePortfolio";
import { ExtendedPot } from "../home/HomeScreen";
import { Banner } from "../home/Notes";
import { RunBadges } from "../profiles/RunBadges";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CompanyTile } from "../ui/CompanyTile";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { FreshNote } from "../ui/FreshNote";
import { Icon } from "../ui/Icon";
import { PortfolioSeg } from "../ui/PortfolioSeg";
import { PotRing } from "../ui/PotRing";
import { ListCard, ListLoading, ListRow, SectionHead } from "../ui/Cards";
import { Change, ExpNotes, StockRow } from "../ui/StockParts";
import { buzz } from "../ui/platform";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { EmptyState, ErrorState } from "../ui/States";
import { Figure, T } from "../ui/Text";
import { Tick } from "../ui/Tick";
import { BookChecks, NextClose, SoldList } from "./Blocks";
import { BookSheet, ClosedSheet, DaySheet } from "./StockSheets";

export function PortfolioScreen() {
  const { run } = useRunCtx(), qc = useQueryClient();
  const refresh = () => Promise.all(["overview", "book", "trades", "md-plan", "md-sold"].map((k) => qc.refetchQueries({ queryKey: [k, run.id], type: "active" })));
  return <Screen anchor="positions" onRefresh={refresh} testID="portfolio"><Portfolio /></Screen>;
}

function Portfolio() {
  const t = useTheme(), { run, overview, stops } = useRunCtx(), { show } = useLocalSearchParams<{ show?: string }>(), tab = show === "closed" ? "closed" : "open";
  const [page, setPage] = useState(0), [order, setOrder] = useState<PhoneSort>("value"), [picked, setOnly] = useState<string | null>(null);
  // the sheet keeps what it shows while it slides away
  const [sheet, setSheet] = useState<Open | Trade | null>(null), [up, setUp] = useState(false), [sorting, setSorting] = useState(false);
  const v = usePortfolio(run, overview, tab, page), { open, b, pot, invested, from, exps } = v, held = open.some((o) => o.kind === "book");
  const show1 = useCallback((o: Open | Trade) => { setSheet(o); setUp(true); }, []), close = useCallback(() => setUp(false), []);
  const go = useCallback((to: string) => { setUp(false); router.push(to as never); }, []);
  const only = picked === null || picked === "cash" || open.some((o) => inFilter(picked, secOf(o))) || v.bought.some((o) => inFilter(picked, o.sector)) ? picked : null; // a sector that left the book filters nothing
  // the rows are memoised, so their handler reads the newest list from here
  const openRef = useRef(open);
  useEffect(() => { openRef.current = open; }, [open]);
  const onOpen = useCallback((key: string) => { const o = openRef.current.find((x) => openKey(x) === key); if (o) show1(o); }, [show1]);
  const rows = phoneOrder(open, order).filter((o) => inFilter(only, secOf(o))), at = sheet && !("id" in sheet) ? rows.findIndex((o) => openKey(o) === openKey(sheet)) : -1;
  // the sheet shows the holding as it is now; once it is gone from the book there is nothing left to show
  const key = sheet && !("id" in sheet) ? openKey(sheet) : null, fresh = key === null ? undefined : open.find((o) => openKey(o) === key), now = fresh ?? sheet;
  if (up && key !== null && !fresh && b) setUp(false);
  const prev = rows[at - 1], next = rows[at + 1];
  const nav = at < 0 || rows.length < 2 ? undefined : { prev: at > 0 ? () => setSheet(prev) : null, next: next ? () => setSheet(next) : null, prevLabel: at > 0 ? `Previous: ${prev.symbol}` : "Previous", nextLabel: next ? `Next: ${next.symbol}` : "Next" };
  return (
    <>
      <View style={{ gap: t.space[2] }}>
        <T size="xl" accessibilityRole="header">Portfolio</T>
        {v.countKnown ? <View testID="count" accessible accessibilityLabel={`${v.count}${v.held ? ` · ${money(invested)} invested` : ""}`} style={{ flexDirection: "row", flexWrap: "wrap" }}>
          <T tone="text2">{`${v.count}${v.held ? " · " : ""}`}</T>
          {v.held > 0 && <><Tick soft value={invested} from={from}><T tone="text2">{money(invested)}</T></Tick><T tone="text2">{" invested"}</T></>}</View> : <T>{"\u00a0"}</T>}
        {/* the tabs stand in the same place on all three pages; what can come and go is under them */}
        <PortfolioSeg at={v.showClosed ? "closed" : "open"} />
        <RunBadges run={run} />
        {v.soldNote && <T tone="text2">{v.soldNote}</T>}
        {held && <FreshNote f={v.fresh} what="Holdings" />}
        {held && !v.showClosed && <ExtendedPot v={v.ext} />}
        {v.line && <T tone={v.line.ended ? "down" : "text2"}>{lineText(v.line)}</T>}
        {/* only of a pot and a book that were read: all cash is a ring too, before the first booked close there is none */}
        {!v.showClosed && v.countKnown && pot !== null && pot > 0 && <ErrorBoundary name="Pot ring"><PotRing stocks={[...open.map((o) => ({ symbol: o.symbol, value: o.value, sector: secOf(o) })), ...v.bought]} cash={Math.max(0, pot - invested)} pot={pot} limit={v.sectorLimit} note={v.limits} only={only} onOnly={setOnly} /></ErrorBoundary>}
      </View>
      {v.showClosed ? <Closed run={run} v={v} page={page} setPage={setPage} onOpen={show1} /> : (
        <>
          {v.book.isError && <ErrorState compact what="The stocks in the pot" error={v.book.error} retry={() => { void v.book.refetch(); }} />}
          {open.length ? (
            <>
              {only === "cash" && pot !== null && <T tone="text2">{cashLine(pot - invested)}</T>}
              <SectionHead action={open.length > 1 ? { label: `${PHONE_SORTS.find(([k]) => k === order)![1]} \u2304`, spoken: `Sort by, ${PHONE_SORTS.find(([k]) => k === order)![1]}`, onPress: () => setSorting(true) } : undefined}>Stocks</SectionHead>
              {rows.length > 0 && <ListCard label={!v.multiRule && v.expHeld ? `Open now · ${ruleName(v.expHeld.strategy)}: ${experimentTag(v.expHeld)}` : "Open now"}>
                {rows.map((o) => <OpenRow key={openKey(o)} rowKey={openKey(o)} symbol={o.symbol} value={o.value} gain={o.gain} day={o.kind === "book" ? o.day : null} note={o.kind === "book" ? o.note ?? null : null} from={from} onOpen={onOpen}
                  {...openRowWords(o, { b, multiRule: v.multiRule, exps, current: v.current, ext: v.ext, today: v.today })} keep={o.kind === "book" && (v.ext.state !== "hidden" || !!v.ext.waiting)} />)}
              </ListCard>}
              <Sheet open={sorting} onClose={() => setSorting(false)} title="Sort by" testID="sort-sheet"><ListCard>{PHONE_SORTS.map(([k, l]) => <ListRow key={k} title={l} selected={order === k} chevron={false} end={order === k ? <Icon d="check" size={18} color={t.c.accentText} /> : null} label={l} onPress={() => { buzz("tick"); setOrder(k); setSorting(false); }} />)}</ListCard></Sheet>
            </>
          ) : v.book.isPending && v.paper ? <ListLoading rows={5} label="Loading Holdings" /> : v.book.isError ? null : <EmptyState>{`${v.none.title === "Holdings" ? "" : `${v.none.title}. `}${v.none.line}`}</EmptyState>}
          {b?.session && b.positions.length > 0 && <BookChecks b={b} exits={v.exits} agree={v.booksAgree} />}
          {v.notes.map((n) => <Banner key={n.key} lead={`${ruleName(n.rule)}: ${n.title}.`}>{`${n.text}${n.skipped.map((x) => `\n\u2022 ${x.symbol} was left out: ${x.text}`).join("")}`}</Banner>)}
          {v.hold && <T tone="text2" accessibilityLiveRegion="polite">{carryHoldText(v.hold)}</T>}
          {(v.orders.length > 0 || v.unmatched.length > 0) && <NextClose orders={v.orders} extra={v.unmatched} today={v.today} />}
        </>
      )}
      <Sheet hold="tall" open={up && now !== null} onClose={close} label={now ? stockName(now.symbol) : ""} title={now ? <View accessible accessibilityRole="header"><T size="lg" weight="600">{stockName(now.symbol)}</T><T size="cap" tone="text2">{`${now.symbol} · ${"id" in now ? ruleName(now.strategy) : now.kind === "book" ? ruleName(now.p.rule) : shares(now.p.qty)}`}</T></View> : ""} start={now ? <CompanyTile symbol={now.symbol} size={44} /> : null} nav={nav} testID="stock-sheet">
        {!now ? null : "id" in now ? <ClosedSheet key={now.id} t={now} exp={findExperiment(now.strategy, exps)} go={go} />
          : now.kind === "day" ? <DaySheet key={now.symbol} o={now} exps={exps} go={go} />
          : b ? <BookSheet key={now.symbol} o={now} b={b} exp={findExperiment(now.p.rule, exps)} exits={v.exits} prices={stops?.prices} live={v.markNow(now.symbol)} go={go} /> : null}
      </Sheet>
    </>
  );
}
/** One open row, memoised on its figures and words: a new price redraws only the rows whose figures moved. */
const OpenRow = memo(function OpenRow({ rowKey, symbol, sub, ext, exp, tag, keep, value, gain, day, note, from, onOpen }: { /** an extended-hours window: the line keeps its place while its price is on its way or there is none */ keep: boolean; rowKey: string; symbol: string; sub: string; ext: string | null; exp: string | null; tag: string | null;
  value: number; gain: number | null; day: number | null; note: string | null; from: string; onOpen: (key: string) => void }) {
  const p = day === null ? null : Math.round(day * 100) / 100, name = stockName(symbol);
  return (
    <StockRow symbol={symbol} name={name} sub={sub} flask={!!exp} onPress={() => onOpen(rowKey)}
      label={`${name}, ${money(value)}${gain !== null ? `, ${signedMoney(gain)}` : ""}${p !== null ? `, ${pct(p)} today` : ""}${note ? `, ${note}` : ""}, ${sub}${ext ? `, ${ext}` : ""}${exp ? `, ${exp}` : ""}${tag ? `, ${tag}` : ""}`}
      more={<>{ext || keep ? <T size="cap" tone="text2">{ext ?? "\u00a0"}</T> : null}{tag && <PlanTag>{tag}</PlanTag>}</>}
      end={<><Tick end value={value} from={from}><T size="sm" weight="600">{money(value)}</T></Tick>{gain !== null && <Change v={gain} from={from}>{signedMoney(gain)}</Change>}
        {p !== null ? <Tick end value={p} from={from}><T size="cap" tone="text2"><Figure v={p} size="cap" weight="500">{pct(p)}</Figure>{` today${note ? ` · ${note}` : ""}`}</T></Tick> : note ? <T size="cap" tone="text2">{note}</T> : null}</>} />
  );
});
/** What the next close does with this stock ("Selling tonight"). */
function PlanTag({ children }: { children: string }) {
  const t = useTheme();
  return <View style={{ alignSelf: "flex-start", marginTop: 2, paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.pill, borderWidth: 1, borderColor: t.c.warnLine, backgroundColor: t.c.warnTint }}><T size="cap" weight="600" tone="amber">{children}</T></View>;
}

function Closed({ run, v, page, setPage, onOpen }: { run: Run; v: ReturnType<typeof usePortfolio>; page: number; setPage: (n: number) => void; onOpen: (t: Trade) => void }) {
  const t = useTheme(), { closed, closedRows, sold, soldQ } = v;
  if (closed.isPending) return <ListLoading rows={6} label="Loading Trades" />;
  if (closed.isError) return <ErrorState compact what="Trades" error={closed.error} retry={() => { void closed.refetch(); }} />;
  const { total, rows } = closed.data;
  return (
    <>
      {/* what the rule sold has its own read: while it fails, "nothing sold" is not known */}
      {soldQ.isError && !sold.length && <ErrorState compact what="The sold stocks" error={soldQ.error} retry={() => { void soldQ.refetch(); }} />}
      {sold.length > 0 && <SoldList sold={sold} exps={v.exps} more={sold.length >= v.soldLimit} loading={soldQ.isFetching && soldQ.isPlaceholderData} failed={soldQ.isError} onMore={v.moreSold} />}
      {dayListHidden(closedRows.length, total - (rows.length - closedRows.length), page, sold.length) ? null : (
        <>
          {closedRows.length ? <>{sold.length > 0 && <T weight="600" accessibilityRole="header">Trades</T>}{byDay(closedRows, closedDay).map((d) => (
            <View key={d.day} style={{ gap: t.space[3] }}><SectionHead count={`${d.rows.length} ${v.paper ? "closed" : "in all"}`}>{d.day}</SectionHead>
              <ListCard label={`Trades of ${d.day}`}>{d.rows.map((x) => { const e = findExperiment(x.strategy, v.exps); return (
                <StockRow key={x.id} symbol={x.symbol} name={stockName(x.symbol)} rule={ruleName(x.strategy)} flask={!!e} sub={closedWhy(x)} onPress={() => onOpen(x)}
                  label={`${stockName(x.symbol)}, ${signedMoney(x.pnl_usd)}, ${R(x.pnl_usd, x.risk_usd)}, ${ruleName(x.strategy)}, ${exitText(x.exit_reason)}${e ? `, ${experimentTag(e)}` : ""}`}
                  end={<><Change v={x.pnl_usd}>{signedMoney(x.pnl_usd)}</Change><T size="cap" tone="text2">{R(x.pnl_usd, x.risk_usd)}</T></>} />); })}</ListCard></View>))}
            <ExpNotes notes={experimentNotes(closedRows.map((x) => x.strategy), v.exps)} /></>
            : v.paper && soldQ.isPending ? <ListLoading rows={6} label="Loading Trades" /> : v.soldNote || (soldQ.isError && !sold.length) ? null : <EmptyState>{noTrades(run)}</EmptyState>}
          {(page > 0 || total > TRADES_PAGE) && <View accessibilityLabel="Pages" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: t.space[3] }}>
            <Button small label="Newer" disabled={page === 0} onPress={() => setPage(page - 1)} />
            <T size="sm" tone="text2" accessibilityLiveRegion="polite">{pagerText(closedRows.length === rows.length, total, page)}</T>
            <Button small label="Older" disabled={(page + 1) * TRADES_PAGE >= total} onPress={() => setPage(page + 1)} />
          </View>}
        </>
      )}
    </>
  );
}
