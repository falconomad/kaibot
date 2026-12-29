// Home, the web's page (pages/Home.tsx) on a phone, in the same order: the pot and its changes, what comes next, the
// chart, the holdings, then the quiet notes and Details. Every figure and sentence comes from lib/homeview.ts, which the
// web's Home draws too; this file only lays them out.
import { openPage } from "@/openPage";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useEffect, useState } from "react";
import { View, useWindowDimensions } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { RANGES, type RangeKey } from "@kaibot/shared/chartwords";
import { EXT_GHOST, type ExtView, extLines } from "@kaibot/shared/extended";
import { dateEt, day, money, pct, R, signedMoney } from "@kaibot/shared/fmt";
import { homeView } from "@kaibot/shared/homeview";
import { type HoldingRowData, holdLine, movers } from "@kaibot/shared/holdrows";
import { shortName } from "@kaibot/shared/companies";
import { SAME_AMOUNT_NOTE, vsSameText, vsSpyText } from "@kaibot/shared/marks";
import { LEVELS } from "@kaibot/shared/model";
import { DEST } from "@kaibot/shared/navmap";
import { PRICE_SOURCE, lagFreshness } from "@kaibot/shared/ownernotes";
import { STALE } from "@kaibot/shared/poll";
import { asOfLine } from "@kaibot/shared/snapshot";
import { noHoldings, soldSince } from "@kaibot/shared/startover";
import { startState, startWords } from "@kaibot/shared/startstate";
import { homeFacts, newRunFact } from "@kaibot/shared/statusrows";
import { useBook } from "@kaibot/shared/useBook";
import { heldBook } from "@kaibot/shared/book";
import { useExtended } from "@kaibot/shared/useExtended";
import { useMarks } from "@kaibot/shared/useMarks";
import { RunBadges } from "../profiles/RunBadges";
import { runOver } from "@kaibot/shared/endline";
import { useFrame, useRunCtx } from "../run";
import { useTheme } from "../theme";
import { ListCard, ListLoading, ListRow, SectionHead } from "../ui/Cards";
import { CompanyTile } from "../ui/CompanyTile";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { FreshNote } from "../ui/FreshNote";
import { Icon } from "../ui/Icon";
import { InOrder } from "../ui/InOrder";
import { KV } from "../ui/KV";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Pill } from "../ui/Pill";
import { PotChart } from "../ui/PotChart";
import { Row, Rows } from "../ui/Row";
import { Screen } from "../ui/Screen";
import { Bar, Ghost, Kept } from "../ui/Skeleton";
import { Arrive } from "../ui/arrive";
import { PageShape } from "../ui/PageShape";
import { Segmented } from "../ui/Segmented";
import { EmptyState, ErrorState, Loading } from "../ui/States";
import { Figure, T } from "../ui/Text";
import { Tick } from "../ui/Tick";
import { fetchNotices } from "@kaibot/shared/notices";
import { api } from "../webapi";
import { Banner, DailyNoteCard, FactRow, Headlines, MarketNotices, SinceLastLook, UpcomingEarnings } from "./Notes";

type HomeView = ReturnType<typeof homeView>;
/** The longest the first figures wait for the book, the line and the engine's record beside them (as on the web). */
const FIRST_MS = 2_500;
export function HomeScreen() {
  const f = useFrame(), ctx = useRunCtx(), { run, overview } = ctx, qc = useQueryClient();
  const refresh = () => Promise.all([qc.refetchQueries({ queryKey: ["runs"] }), qc.refetchQueries({ queryKey: ["overview", run.id] }), qc.refetchQueries({ queryKey: ["book", run.id] }), qc.refetchQueries({ queryKey: ["equity_series", run.id] })]);
  return (
    <Screen anchor="home" onRefresh={refresh} testID="home">
      {ctx.overviewError ? <ErrorState what="The run overview" error={ctx.overviewError} retry={ctx.retryOverview} /> : overview ? <Live online={f?.online ?? true} /> : <PageShape path="/" />}
    </Screen>
  );
}

function Live({ online }: { online: boolean }) {
  const t = useTheme(), { run, runs, overview: maybe, meters, risk, pickRun, link, asOf: stored, filling } = useRunCtx(), overview = maybe!, paper = run.kind === "paper";
  const trades = useQuery({ queryKey: ["trades-all", run.id], queryFn: () => api.trades(run.id, 500, 0), enabled: run.kind === "replay" });
  const chapters = useQuery({ queryKey: ["chapters", run.id], queryFn: () => api.chapters(run.id), enabled: paper, staleTime: STALE.daily, retry: false });
  const { series, book: bookQ } = useBook(run), mk = useMarks(run, overview), lines = bookQ.isLoading || series.isLoading;
  // the last visit's book and line stay, under their time, until the new ones are here too (owner, 24 Dec 2026)
  const [last, setLast] = useState(stored);
  if (stored && stored !== last) setLast(stored);
  const asOf = stored ?? (lines ? last : null), soon = mk.waiting || (!!asOf && !!mk.marks);
  const [first, setFirst] = useState(true);
  useEffect(() => { const id = setTimeout(() => setFirst(false), FIRST_MS); return () => clearTimeout(id); }, []);
  const book0 = heldBook(bookQ.data ?? asOf?.book ?? undefined, overview?.ledger), ext = useExtended(run, book0);
  const health = useQuery<Awaited<ReturnType<typeof api.health>>>({ queryKey: ["health"], queryFn: api.health, enabled: false });
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: fetchNotices, enabled: false });
  const [range, setRange] = useState<RangeKey>("ALL");
  const v = homeView({ run, runs: runs ?? [], overview, book: book0, series: series.data ?? asOf?.series ?? undefined, marks: asOf ? null : mk.marks, events: health.data?.events, calendar: calendar.data?.sessions,
    link, stored: !!asOf, range, watching: mk.watching, pricesAt: mk.pricesAt });
  const narrow = useWindowDimensions().width <= 360; // as on the web: the line's time needs the calendar's room
  const beat = overview.heartbeat.find((h) => h.process === "engine"), start = startWords(startState(run, overview, undefined, !!(v.chip.lost || v.chip.checking))), quiet = paper && !v.ended && !asOf;
  // asked for at the same moment, so drawn once, whole; what is later than FIRST_MS comes in on its own
  if (first && !asOf && filling !== undefined && (filling || lines)) return <PageShape path="/" />;
  return (
    <>
      <Arrive gap={t.space[1]}>
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: t.space[2] }}><T weight="500" tone="text2" accessibilityRole="header">{run.kind === "replay" ? "Pot at the end of the replay" : v.newer?.status === "scheduled" ? "Last run (ended)" : v.ended ? "Paper pot · run ended" : "Paper pot"}</T>
          {asOf && <T size="sm" tone="text2">{asOfLine(asOf.at, online)}</T>}</View>
        <Tick value={v.pot} from={v.src}><T size="hero" testID="pot" adjustsFontSizeToFit numberOfLines={1} style={{ paddingRight: 4 }}>{money(v.pot)}</T></Tick>
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[2], rowGap: t.space[1] }}>
          <Tick value={v.allTime} from={v.src}><Pill v={v.allTime}>{`${signedMoney(v.allTime)} all time`}</Pill></Tick>
          {v.rangeChange ? <Pill v={v.rangeChange.usd}>{`${signedMoney(v.rangeChange.usd)} ${v.rangeChange.words}`}</Pill>
            : soon ? <Bar w={120} h={24} s="chip" /> : v.live && v.live.dayPnl !== null && <Tick value={v.live.dayPnl} from={v.src}><Pill v={v.live.dayPnl}>{`${signedMoney(v.live.dayPnl)} ${v.live.dayLabel}`}</Pill></Tick>}
          {v.vsSame !== null && <T size="sm" weight="600" tone="text2" testID="vs">{vsSameText(v.vsSame, v.spyAt, true, v.end?.spyGap)}</T>}
        </View>
        <RunBadges run={run} />
        <FreshNote f={v.potFresh} what="Pot" />
        {paper && !v.ended && <ExtendedPot v={ext} waiting={!!asOf} />}
        {paper && !v.ended && <FreshNote f={lagFreshness(beat?.detail)} what="Figures" />}
        {v.next && (
          <Card onPress={() => openPage(DEST.rule)} accessibilityLabel={v.next.text} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], borderRadius: t.radius.row, paddingVertical: t.space[3], marginTop: t.space[2] }}>
            {!narrow && <Icon d="calendar" size={19} color={t.c.seaInk} />}<T size="sm" numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.85} style={{ flex: 1 }}>{v.next.short}</T><Icon d="chevron" size={18} color={t.c.seaInk} />
          </Card>)}
      </Arrive>

      {/* the news at the top, under the pot, as on the web (owner, 23 Dec 2026); alerts stay above it, in the shell */}
      {paper && !v.ended && <ErrorBoundary name="Headlines"><Headlines fresh={v.newsFresh} /></ErrorBoundary>}

      <ErrorBoundary name="Pot chart"><Card style={{ borderRadius: 20, padding: 14 }}><PotChart data={v.shown} start={v.chartStart} peaks={v.shownBelow} endLine={v.endL?.pct ?? null} same={v.sameAll} caption={paper ? v.caption ?? "" : null}
        base={v.range === "ALL" || !v.shown.length ? { pot: run.amount_usd, spy: run.amount_usd, same: run.amount_usd } : { pot: v.shown[0].pot, spy: v.shown[0].spy, ...(v.shown[0].spyMatched !== undefined ? { same: v.shown[0].spyMatched } : {}) }}
        markers={(chapters.data ?? []).filter((c) => c.version > 0 && c.from).map((c) => ({ session: c.from.slice(0, 10), label: "Changed" }))}
        controls={v.ranges.length > 1 ? <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[2] }}>
          <Segmented dense label="Chart range" items={RANGES.filter(([k]) => v.ranges.includes(k)).map(([k, , label]) => [k, label] as const)} value={v.range} onChange={setRange} />
          {v.rangeChange && <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><Figure v={v.rangeChange.usd} size="sm">{`${signedMoney(v.rangeChange.usd)} (${v.rangeChange.pct})`}</Figure></View>}</View> : null} /></Card></ErrorBoundary>

      {paper && <ErrorBoundary name="Holdings"><TopHoldings waiting={soon} loading={!v.book && !bookQ.isError} rows={v.rows} max={v.book?.positions.length ? null : run.level ? LEVELS[run.level].maxPositions : null} none={noHoldings(v.book, bookQ.isError, !v.ended && !runOver(overview, run.id))} more={v.book?.now?.bought.length ?? 0} note={soldSince(v.book)} fresh={v.rowsFresh} from={v.live?.live ? "live" : v.live?.engine ? "engine" : "close"} /></ErrorBoundary>}

      <SectionHead>What to know</SectionHead>
      <ListCard label="What to know">
        {v.newer && <FactRow f={newRunFact(v.newer, overview)} onShow={pickRun ? () => pickRun(v.newer!.id) : undefined} />}
        {homeFacts({ run, overview, risk, engineLive: v.chip.live, engine: v.chip, book: v.book, events: health.data?.events }).filter((x) => !x.dup).map((x) => <FactRow key={x.key} f={x} />)}
        <Details v={v} meters={meters} />
      </ListCard>
      <InOrder gap={t.space[4]} parts={[
      quiet && <ErrorBoundary key="since" name="SinceLastLook"><SinceLastLook run={run} /></ErrorBoundary>,
      start && <Banner key="start" warn={start.warn} lead={start.lead}>{start.text}</Banner>,
      paper && <ErrorBoundary key="notices" name="MarketNotices"><MarketNotices /></ErrorBoundary>,
      paper && !v.ended && <ErrorBoundary key="earnings" name="UpcomingEarnings"><UpcomingEarnings held={v.book && [...v.book.positions, ...v.book.now?.bought ?? []].map((p) => p.symbol)} /></ErrorBoundary>,
      v.note && <ErrorBoundary key="note" name="DailyNoteCard"><DailyNoteCard note={v.note} /></ErrorBoundary>,
      ]} />
      {run.kind === "replay" && (trades.isError ? <ErrorState what="Trades" error={trades.error} retry={() => { void trades.refetch(); }} /> : trades.isPending ? <Loading what="Trades" />
        : <LastDay rows={trades.data.rows} daily={overview.daily} />)}
    </>
  );
}

/** The latest extended-hours estimate, on its own muted lines: it never replaces the pot. As on the web, its place is there,
 *  in grey, from the first moment (`waiting`: the page knows the answer is on its way), as high as the longest answer. */
export function ExtendedPot({ v, waiting = false }: { v: ExtView; waiting?: boolean }) {
  const hidden = v.state === "hidden", wait = hidden ? !!v.waiting : waiting;
  if (hidden && !wait) return null;
  if (hidden || wait) return <View testID="ext-wait"><Ghost size="sm">{EXT_GHOST[0]}</Ghost><Ghost size="cap">{EXT_GHOST[1]}</Ghost></View>;
  return <View testID="ext-pot">{extLines(v).map((x, i) => <Kept key={i} size={i ? "cap" : "sm"} room={EXT_GHOST[i]}>{x}</Kept>)}</View>;
}
function TopHoldings({ waiting, loading, rows, max, none, more, note, fresh, from }: { /** R5-APP-1: how many stocks were bought since the last close, which have no row yet, and what was traded since then */ more: number; note: string | null; /** live prices are on their way: the "today" lines keep their place */ waiting: boolean; loading: boolean; rows: HoldingRowData[]; max: number | null; none?: { title: string; line: string }; fresh: HomeView["rowsFresh"]; from: string }) {
  const t = useTheme(), moved = movers(rows);
  return (
    <View style={{ gap: t.space[3] }}>
      <SectionHead action={{ label: rows.length > 3 ? `See all ${rows.length + more}` : "Portfolio", to: "/positions", go: true }}>{rows.length ? `Holding ${rows.length + more}${max ? ` of ${max}` : ""}` : none?.title ?? "Holdings"}</SectionHead>
      {rows.length > 0 && <FreshNote f={fresh} what="Holdings" />}
      {rows.length > 0 && (moved || waiting) && <T size="sm" tone="text2">{moved ? "Today's biggest moves" : " "}</T>}
      {rows.length > 0 ? <ListCard label="Holdings">{(moved ?? rows.slice(0, 3)).map((r, i) => <HoldRow key={i} r={r} from={from} waiting={waiting && !!r.book} />)}</ListCard> : null}
      {rows.length ? note && <T size="sm" tone="text2">{note}</T> : loading ? <ListLoading rows={3} label={none?.line ?? "Loading the holdings"} /> : none?.line ? <T size="sm" tone="text2">{none.line}</T> : null}
    </View>
  );
}
function HoldRow({ r, from, waiting }: { r: HoldingRowData; from: string; waiting: boolean }) {
  const t = useTheme(), p = r.day === null || r.day === undefined ? null : Math.round(r.day * 100) / 100, line = holdLine(r, shortName(r.symbol));
  return (
    <ListRow lead={<CompanyTile symbol={r.symbol} size={40} />} title={r.symbol} chevron={false} onPress={() => openPage(r.to as never)}
      label={`${r.symbol}, ${money(r.value)}${r.gain !== null ? `, ${signedMoney(r.gain)}` : ""}${p !== null ? `, ${pct(p)} today` : ""}${line ? `, ${line}` : ""}${r.note ? `, ${r.note}` : ""}`}
      sub={<View>{line ? <T size="cap" tone="text2" numberOfLines={1}>{line}</T> : null}{r.bar && <PriceBar {...r.bar} />}</View>}
      end={<View style={{ alignItems: "flex-end", gap: 2, marginLeft: t.space[1] }}><Tick end value={r.value} from={from}><T size="sm" weight="600">{money(r.value)}</T></Tick>
        {r.gain !== null && <Pill v={r.gain}>{signedMoney(r.gain)}</Pill>}
        {p !== null ? <T size="cap" tone="text2"><Figure v={p} size="cap" weight="500">{pct(p)}</Figure>{` today${r.note ? ` · ${r.note}` : ""}`}</T> : r.note || waiting ? <T size="cap" tone="text2">{r.note || " "}</T> : null}</View>} />
  );
}
/** Where the price is between the stop and the target; the piece from the price paid to it in the result's colour. */
function PriceBar({ stop, now, target, paid }: { stop: number; now: number; target: number; paid?: number }) {
  const t = useTheme(), on = (v: number) => Math.max(0, Math.min(1, (v - stop) / (target - stop))) * 100, at = on(now), p = paid === undefined ? at : on(paid);
  return (
    <View style={{ height: 12, maxWidth: 180, justifyContent: "center" }}>
      <View style={{ height: 4, borderRadius: 2, backgroundColor: t.c.surface2 }}><View style={{ position: "absolute", left: `${Math.min(at, p)}%`, width: `${Math.abs(at - p)}%`, height: 4, borderRadius: 2, backgroundColor: at < p ? t.c.loss : t.c.gain }} /></View>
      <View style={{ position: "absolute", left: `${at}%`, marginLeft: -5, width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.text }} />
    </View>
  );
}

function LastDay({ rows, daily }: { rows: Awaited<ReturnType<typeof api.trades>>["rows"]; daily: { session: string; trades: number }[] }) {
  const last = [...daily].reverse().find((d) => d.trades > 0), list = last ? rows.filter((x) => x.entry_ts.slice(0, 10) === last.session) : [];
  return (
    <View style={{ gap: 8 }}><T size="lg" weight="600" accessibilityRole="header">{last ? `Trades on ${day(last.session)}, the last trading day` : "Trades"}</T>
      {list.length ? <Rows>{list.map((x) => <Row key={x.id} start={<CompanyTile symbol={x.symbol} />} title={x.symbol} sub={dateEt(x.entry_ts)} end={<><Pill v={x.pnl_usd}>{signedMoney(x.pnl_usd)}</Pill><T size="cap" tone="text2">{R(x.pnl_usd, x.risk_usd)}</T></>} onPress={() => router.push(`/positions/${x.id}` as never)} />)}</Rows> : <EmptyState>No trades yet.</EmptyState>}</View>
  );
}

function Details({ v, meters }: { v: HomeView; meters: ReturnType<typeof useRunCtx>["meters"] }) {
  const { run } = useRunCtx(), paper = run.kind === "paper", on = paper && !v.ended, l = on ? meters?.limits : undefined, c = v.spyAt === "close" ? " (last close)" : "", sign = (n: number) => pct(n), t = useTheme(), [open, setOpen] = useState(false);
  const limits = [v.runRule?.capPct != null ? `up to ${v.runRule.capPct}% invested` : null, v.endL ? `ends at ${Number(v.endL.pct.toFixed(1))}% below its peak` : null].filter(Boolean).join(" · ") || `what ${NAME} follows, and what you can change`;
  return (
    <View>
      <ListRow icon="M6 20 V13 M12 20 V5 M18 20 V9" tone="blue" title="Details" sub="Against the S&P 500, real money, the rule" expanded={open} onPress={() => setOpen(!open)} testID="home-details" />
      {open && <View style={{ gap: t.space[3], paddingHorizontal: 14, paddingBottom: t.space[5] }}>
      <View>
        <KV first k={`S&P 500 (SPY) price, same start${c}`}>{sign(v.spyPct)}</KV>
        <KV k={vsSpyText(v.vsSpy, v.spyAt, false, v.end?.spyGap)}>{money(Math.abs(v.vsSpy))}</KV>
        {v.vsSame !== null && v.samePct !== null && <><KV k={`The same amount in SPY (at the pot's invested share)${c}`}>{sign(v.samePct)}</KV><KV k={vsSameText(v.vsSame, v.spyAt, false, v.end?.spyGap)}>{money(Math.abs(v.vsSame))}</KV></>}
      </View>
      {v.vsSame !== null && <T size="cap" tone="text2">{`The same amount in SPY: ${SAME_AMOUNT_NOTE.split(": ")[0]}.`}</T>}
      {l && <Meter label="Below peak" value={`${l.dd.toFixed(1)}% below peak${l.runDd < 100 ? ` (ends at ${Number(l.runDd.toFixed(1))}%)` : ""}`} frac={l.dd / l.runDd} />}
      <T weight="600" accessibilityRole="header">Good enough for real money?</T>
      <T size="sm">{"No rule trades real money unless it passes its pass mark. The test counts closed trades on the current version; the rule that trades now books none, so it can neither pass nor fail there, and real money stays barred for it. Its paper run is judged by how closely it tracks its replay instead."}</T>
      <Button kind="link" label="Details: Rule › Evidence" onPress={() => openPage(DEST.rule)} />
      {paper && <T size="sm" tone="text2">{PRICE_SOURCE}</T>}
      {paper && <T size="sm" tone="text2">{`The pot is the ${money(run.amount_usd).replace(/\.00$/, "")} this run started with, and what became of it. It sits inside a larger paper account at the broker, so the broker's own total is higher.`}</T>}
      <T size="sm" tone="text2">{`Reported P&L is the worse of broker fills and the stricter cost model.${on ? " Pause buying or sell everything on Safety." : ""}`}</T>
      <Rows><Row title="Rule and its limits" sub={limits} chevron onPress={() => openPage(DEST.rule)} /><Row title={`How ${NAME} decides`} sub="Seven steps, in plain words" chevron onPress={() => openPage("/how")} />{paper ? <Row title="Safety" sub={on ? "Pause buying, or sell everything and end the run" : "Its safety checks"} chevron onPress={() => openPage("/safety")} /> : null}</Rows>
      </View>}
    </View>
  );
}
export function Meter({ label, value, frac }: { label: string; value: string; frac: number }) {
  const t = useTheme(), at = Math.min(1, Math.max(0, frac));
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel={`${label}: ${value}`} accessibilityValue={{ min: 0, max: 100, now: Math.round(at * 100) }} style={{ gap: t.space[2], padding: t.space[3], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
      <T size="cap" caps tone="text3">{label}</T><T size="cap">{value}</T>
      <View style={{ height: 6, borderRadius: 3, backgroundColor: t.c.surface2, overflow: "hidden" }}><View style={{ width: `${at * 100}%`, height: 6, borderRadius: 3, backgroundColor: frac >= 0.8 ? t.c.fail : t.c.accent }} /></View>
    </View>
  );
}
