// Portfolio, the web's page (pages/Positions.tsx) at a phone's width: what is held now and what was held. The data, the
// order and the words come from lib/usePortfolio.ts and lib/portfolioview.ts. A tap opens the stock's sheet.
import { useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { memo, useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { findExperiment, experimentTag } from "@kaibot/shared/experiment";
import { ruleName } from "@kaibot/shared/explain";
import { R, money, pct, signedMoney } from "@kaibot/shared/fmt";
import { BOOK_LEVELS } from "@kaibot/shared/model";
import { lineText } from "@kaibot/shared/multiday";
import { carryHoldText } from "@kaibot/shared/plantoday";
import { NO_TRADES, type Open, PHONE_SORTS, type PhoneSort, TRADES_PAGE, cashLine, closedLine, countWords, dayListHidden, openKey, openRowWords, pagerText, phoneOrder, secOf, shareWords } from "@kaibot/shared/portfolioview";
import type { Trade } from "@kaibot/shared/types";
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
import { Chip, Pill } from "../ui/Pill";
import { PortfolioSeg } from "../ui/PortfolioSeg";
import { PotRing } from "../ui/PotRing";
import { Row, Rows } from "../ui/Row";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { EmptyState, ErrorState, Loading } from "../ui/States";
import { Figure, T } from "../ui/Text";
import { Tick } from "../ui/Tick";
import { BookChecks, NextClose, SectorFold, SoldList } from "./Blocks";
import { BookSheet, ClosedSheet, DaySheet } from "./StockSheets";

export function PortfolioScreen() {
  const { run } = useRunCtx(), qc = useQueryClient();
  const refresh = () => Promise.all(["overview", "book", "trades", "md-plan", "md-sold"].map((k) => qc.refetchQueries({ queryKey: [k, run.id], type: "active" })));
  return <Screen anchor="positions" onRefresh={refresh} testID="portfolio"><Portfolio /></Screen>;
}

function Portfolio() {
  const t = useTheme(), { run, overview } = useRunCtx(), { show } = useLocalSearchParams<{ show?: string }>(), tab = show === "closed" ? "closed" : "open";
  const [page, setPage] = useState(0), [order, setOrder] = useState<PhoneSort>("value"), [only, setOnly] = useState<string | null>(null);
  // the sheet keeps what it shows while it slides away
  const [sheet, setSheet] = useState<Open | Trade | null>(null), [up, setUp] = useState(false);
  const v = usePortfolio(run, overview, tab, page), { open, b, pot, invested, from, exps } = v, held = open.some((o) => o.kind === "book");
  const show1 = useCallback((o: Open | Trade) => { setSheet(o); setUp(true); }, []), close = useCallback(() => setUp(false), []);
  const go = useCallback((to: string) => { setUp(false); router.push(to as never); }, []);
  // the rows are memoised, so their handler reads the newest list from here
  const openRef = useRef(open);
  useEffect(() => { openRef.current = open; }, [open]);
  const onOpen = useCallback((key: string) => { const o = openRef.current.find((x) => openKey(x) === key); if (o) show1(o); }, [show1]);
  const rows = phoneOrder(open, order).filter((o) => inFilter(only, secOf(o))), at = sheet && !("id" in sheet) ? rows.findIndex((o) => openKey(o) === openKey(sheet)) : -1;
  const prev = rows[at - 1], next = rows[at + 1];
  const nav = at < 0 || rows.length < 2 ? undefined : { prev: at > 0 ? () => setSheet(prev) : null, next: next ? () => setSheet(next) : null, prevLabel: at > 0 ? `Previous: ${prev.symbol}` : "Previous", nextLabel: next ? `Next: ${next.symbol}` : "Next" };
  return (
    <>
      <View style={{ gap: t.space[2] }}>
        <T size="xl" accessibilityRole="header">Portfolio</T>
        {v.countKnown ? <Tick value={open.length ? invested : null} from={from}><T tone="text2" testID="count">{`${countWords(open.length, v.paper)}${open.length ? ` · ${money(invested)} invested` : ""}${shareWords(open.length, invested, pot)}`}</T></Tick> : <T>{"\u00a0"}</T>}
        <RunBadges run={run} />
        {held && <FreshNote f={v.fresh} what="Holdings" />}
        {held && <ExtendedPot v={v.ext} />}
        {v.line && <T tone={v.line.ended ? "down" : "text2"}>{lineText(v.line)}</T>}
        {/* only of a pot and a book that were read: all cash is a ring too, before the first booked close there is none */}
        {!v.showClosed && v.countKnown && pot !== null && pot > 0 && <ErrorBoundary name="Pot ring"><PotRing stocks={open.map((o) => ({ symbol: o.symbol, value: o.value, sector: secOf(o) }))} cash={Math.max(0, pot - invested)} pot={pot} limit={run.level ? BOOK_LEVELS[run.level].sectorPct : null} only={only} onOnly={setOnly} /></ErrorBoundary>}
        <PortfolioSeg at={v.showClosed ? "closed" : "open"} />
      </View>
      {v.showClosed ? <Closed v={v} page={page} setPage={setPage} onOpen={show1} /> : (
        <>
          {v.book.isError && <ErrorState compact what="The stocks in the pot" error={v.book.error} retry={() => { void v.book.refetch(); }} />}
          {open.length ? (
            <>
              {only === "cash" && pot !== null && <T tone="text2">{cashLine(pot - invested)}</T>}
              {open.length > 1 && <View accessibilityLabel="Sort by" style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>{PHONE_SORTS.map(([k, l]) => <Chip key={k} label={l} on={order === k} onPress={() => setOrder(k)} style={{ paddingHorizontal: t.space[4] }} />)}</View>}
              {rows.length > 0 && <Rows label={!v.multiRule && v.expHeld ? `Open now · ${ruleName(v.expHeld.strategy)}: ${experimentTag(v.expHeld)}` : "Open now"}>
                {rows.map((o) => <OpenRow key={openKey(o)} rowKey={openKey(o)} symbol={o.symbol} value={o.value} gain={o.gain} day={o.kind === "book" ? o.day : null} note={o.kind === "book" ? o.note ?? null : null} from={from} onOpen={onOpen}
                  {...openRowWords(o, { b, multiRule: v.multiRule, exps, current: v.current, ext: v.ext })} />)}
              </Rows>}
            </>
          ) : v.book.isPending && v.paper ? <Loading what="Holdings" /> : v.book.isError ? null : <EmptyState>{`${v.none.title === "Holdings" ? "" : `${v.none.title}. `}${v.none.line}`}</EmptyState>}
          {b?.session && b.positions.length > 0 && <BookChecks b={b} exits={v.exits} />}
          {b?.session && b.positions.length > 0 && <SectorFold book={b} level={run.level} />}
          {v.notes.map((n) => <Banner key={n.key} lead={`${ruleName(n.rule)}: ${n.title}.`}>{`${n.text}${n.skipped.map((x) => `\n\u2022 ${x.symbol} was left out: ${x.text}`).join("")}`}</Banner>)}
          {v.hold && <T tone="text2" accessibilityLiveRegion="polite">{carryHoldText(v.hold)}</T>}
          {(v.orders.length > 0 || v.unmatched.length > 0) && <NextClose orders={v.orders} extra={v.unmatched} today={v.today} />}
        </>
      )}
      <Sheet open={up && sheet !== null} onClose={close} title={sheet?.symbol ?? ""} start={sheet ? <CompanyTile symbol={sheet.symbol} size={40} /> : null} nav={nav} testID="stock-sheet">
        {!sheet ? null : "id" in sheet ? <ClosedSheet key={sheet.id} t={sheet} exp={findExperiment(sheet.strategy, exps)} go={go} />
          : sheet.kind === "day" ? <DaySheet key={sheet.symbol} o={sheet} exps={exps} go={go} />
          : b ? <BookSheet key={sheet.symbol} o={sheet} b={b} exp={findExperiment(sheet.p.rule, exps)} exits={v.exits} live={v.markNow(sheet.symbol)} go={go} /> : null}
      </Sheet>
    </>
  );
}
/** One open row, memoised on its figures and words: a new price redraws only the rows whose figures moved. */
const OpenRow = memo(function OpenRow({ rowKey, symbol, sub, ext, exp, tag, value, gain, day, note, from, onOpen }: { rowKey: string; symbol: string; sub: string; ext: string | null; exp: string | null; tag: string | null;
  value: number; gain: number | null; day: number | null; note: string | null; from: string; onOpen: (key: string) => void }) {
  const t = useTheme(), p = day === null ? null : Math.round(day * 100) / 100;
  return (
    <Row symbol={symbol} start={<CompanyTile symbol={symbol} size={44} />} title={symbol} onPress={() => onOpen(rowKey)} accessibilityHint="Opens the stock's sheet"
      accessibilityLabel={`${symbol}, ${money(value)}${gain !== null ? `, ${signedMoney(gain)}` : ""}${p !== null ? `, ${pct(p)} today` : ""}${note ? `, ${note}` : ""}, ${sub}${ext ? `, ${ext}` : ""}${exp ? `, ${exp}` : ""}${tag ? `, ${tag}` : ""}`}
      sub={<><T size="sm" tone="text2">{sub}</T>{ext && <T size="cap" tone="text2">{ext}</T>}
        {(exp || tag) && <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[1], marginTop: t.space[1] }}>{exp && <RowExp />}{tag && <View style={{ paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.tag, borderWidth: 1, borderColor: t.c.warnLine, backgroundColor: t.c.warnTint }}><T size="cap" weight="600" tone="amber">{tag}</T></View>}</View>}</>}
      end={<><Tick end value={value} from={from}><T size="sm" weight="600">{money(value)}</T></Tick>
        {gain !== null && <Tick end value={gain} from={from}><Pill v={gain}>{signedMoney(gain)}</Pill></Tick>}
        {p !== null ? <Tick end value={p} from={from}><T size="cap" tone="text2"><Figure v={p} size="cap" weight="500">{pct(p)}</Figure>{` today${note ? ` · ${note}` : ""}`}</T></Tick> : note ? <T size="cap" tone="text2">{note}</T> : null}</>} />
  );
});
/** The row's experiment tag is one word, as on the web; the whole sentence is in the row's label and its sheet. */
function RowExp() {
  const t = useTheme();
  return <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: t.space[1], paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.tag, borderWidth: 1, borderStyle: "dashed", borderColor: t.c.expLine, backgroundColor: t.c.expBg }}>
    <Icon d="flask" size={12} color={t.c.expText} /><T size="cap" weight="600" style={{ color: t.c.expText }}>Experiment</T></View>;
}

function Closed({ v, page, setPage, onOpen }: { v: ReturnType<typeof usePortfolio>; page: number; setPage: (n: number) => void; onOpen: (t: Trade) => void }) {
  const t = useTheme(), { closed, closedRows, sold, soldQ } = v;
  if (closed.isPending) return <Loading what="Trades" />;
  if (closed.isError) return <ErrorState compact what="Trades" error={closed.error} retry={() => { void closed.refetch(); }} />;
  const { total, rows } = closed.data;
  return (
    <>
      {sold.length > 0 && <SoldList sold={sold} more={sold.length >= v.soldLimit} loading={soldQ.isFetching && soldQ.isPlaceholderData} failed={soldQ.isError} onMore={v.moreSold} />}
      {dayListHidden(closedRows.length, total - (rows.length - closedRows.length), page, sold.length) ? null : (
        <>
          {closedRows.length ? <Rows label="Trades">{closedRows.map((x) => { const e = findExperiment(x.strategy, v.exps); return (
            <Row key={x.id} symbol={x.symbol} start={<CompanyTile symbol={x.symbol} size={44} />} title={x.symbol} onPress={() => onOpen(x)} accessibilityHint="Opens the trade's sheet"
              accessibilityLabel={`${x.symbol}, ${signedMoney(x.pnl_usd)}, ${R(x.pnl_usd, x.risk_usd)}, ${closedLine(x)}${e ? `, ${experimentTag(e)}` : ""}`}
              sub={<><T size="sm" tone="text2">{closedLine(x)}</T>{e && <RowExp />}</>} end={<><Pill v={x.pnl_usd} size="md">{signedMoney(x.pnl_usd)}</Pill><T size="sm" weight="600" tone="text2">{R(x.pnl_usd, x.risk_usd)}</T></>} />); })}</Rows>
            : <EmptyState>{NO_TRADES}</EmptyState>}
          <View accessibilityLabel="Pages" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: t.space[3] }}>
            <Button small label="Newer" disabled={page === 0} onPress={() => setPage(page - 1)} />
            <T size="sm" tone="text2" accessibilityLiveRegion="polite">{pagerText(closedRows.length === rows.length, total, page)}</T>
            <Button small label="Older" disabled={(page + 1) * TRADES_PAGE >= total} onPress={() => setPage(page + 1)} />
          </View>
        </>
      )}
    </>
  );
}
