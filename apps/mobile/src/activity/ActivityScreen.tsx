// Activity (the web's pages/Activity.tsx; rows and words: lib/useActivity.ts, lib/activityview.ts): what kaibo did and
// passed on, newest first, a card per day. The filter is in the address, as on the web. Older entries load at the end.
import { openPage } from "@/openPage";
import { useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { memo, useEffect, useState } from "react";
import { FlatList, RefreshControl, ScrollView, TextInput, View } from "react-native";
import { CLOSED_NOTE, type Filter, ICON, type Row, type RowSheet, type Shown, cleanSymbol, emptyText, rowKey, sheetOf, showParam } from "@kaibot/shared/activityview";
import { type Experiment, findExperiment } from "@kaibot/shared/experiment";
import { experimentView } from "@kaibot/shared/experimentwords";
import { engineChip } from "@kaibot/shared/shellstate";
import { money } from "@kaibot/shared/fmt";
import { usePortfolio } from "@kaibot/shared/usePortfolio";
import { useActivity } from "@kaibot/shared/useActivity";
import { useRunCtx } from "../run";
import { HaltBody } from "../safety/HaltSheet";
import { KvRows } from "../safety/SafetyScreen";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CardChip, ListLoading, SectionHead } from "../ui/Cards";
import { Change, StockRow } from "../ui/StockParts";
import { SideTile } from "../ui/CompanyTile";
import { ExpTag } from "../ui/Experiment";
import { Credit } from "../ui/Credit";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { Icon } from "../ui/Icon";
import { Chip } from "../ui/Pill";
import { PortfolioSeg } from "../ui/PortfolioSeg";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { EmptyState, ErrorState } from "../ui/States";
import { MAX_SCALE, T } from "../ui/Text";
import { face, fontBox } from "../ui/platform";
import { RoomBySignal } from "./RoomBySignal";

const FIND = "M10.5 17 A6.5 6.5 0 1 0 10.5 4 A6.5 6.5 0 1 0 10.5 17 Z M15.5 15.5 L20 20";
const same = (a: string, b: string) => a === b || Date.parse(a) === Date.parse(b);

export function ActivityScreen() {
  const { run, overview } = useRunCtx(), t = useTheme(), qc = useQueryClient(), p = useLocalSearchParams<{ show?: string; at?: string; symbol?: string }>();
  const filter = showParam(p.show ?? null), setFilter = (k: Filter) => router.setParams({ show: k === "all" ? undefined : k });
  const [at, setAt] = useState<string | null>(p.at ?? null), [askedAt, setAskedAt] = useState(p.at);
  const [symbol, setSymbol] = useState<string | null>(cleanSymbol(p.symbol)), [askedSym, setAskedSym] = useState(p.symbol);
  // the page stays mounted under its tab: a new link to it ("Orders for PG", "Since you last looked") counts again
  if (p.at !== askedAt) { setAskedAt(p.at); if (p.at) { setAt(p.at); setSymbol(cleanSymbol(p.symbol)); } } // the row it names may be of another stock
  if (p.symbol !== askedSym) { setAskedSym(p.symbol); if (p.symbol !== undefined) setSymbol(cleanSymbol(p.symbol)); } // "?symbol=" asks for every stock
  const [testOnly, setTestOnly] = useState(false), [open, setOpen] = useState<Row | null>(null), [pulling, setPulling] = useState(false);
  const a = useActivity({ run, overview, filter, symbol, testOnly, engine: (events) => engineChip(overview, run, events) }), { q, rows, loading } = a;
  useEffect(() => {
    if (!at || loading) return;
    const r = rows.find((x) => same(x.ts, at) || (x.kind === "item" && same(x.it.ts, at)));
    if (!r && q.isFetching) return; // the rows of an earlier visit: the one it names may be on its way
    if (r) setOpen(r); // eslint-disable-line react-hooks/set-state-in-effect -- the row a link names, once the rows are there
    setAt(null);
    if (p.at) router.setParams({ at: undefined }); // the same link works a second time (audit 8, round 13)
  }, [at, loading, q.isFetching]); // eslint-disable-line react-hooks/exhaustive-deps
  const refresh = () => { setPulling(true); void qc.refetchQueries({ type: "active" }).finally(() => setPulling(false)); };
  const head = (
    <View style={{ gap: t.space[4], paddingBottom: t.space[4] }}>
      <View style={{ gap: t.space[2] }}><T size="xl" accessibilityRole="header">Portfolio</T><ErrorBoundary name="Portfolio count" fallback={() => null}><PortfolioCount /></ErrorBoundary><PortfolioSeg at="activity" /></View>
      {/* one row, to the screen's edge */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" style={{ marginHorizontal: -t.space[4], marginVertical: -t.space[3], flexGrow: 0 }} contentContainerStyle={{ alignItems: "center", gap: t.space[2], paddingHorizontal: t.space[4], paddingVertical: t.space[3] /* room for the shadows */ }}>
        {a.filters.map(([k, l]) => <Chip key={k} label={l} on={filter === k} onPress={() => setFilter(k)} style={{ paddingHorizontal: t.space[4] }} />)}
        <Find value={symbol} set={(v) => { setSymbol(cleanSymbol(v)); if (p.symbol !== undefined) router.setParams({ symbol: undefined }); }} />
        {(a.testOnlyN > 0 || testOnly) && <Chip label={`Test only${a.testOnlyN ? ` · ${a.testOnlyN}` : ""}`} on={testOnly} accessibilityLabel="Test only: rules that are only measured, never traded" onPress={() => setTestOnly(!testOnly)} />}
      </ScrollView>
      {a.lastPlan && <T tone="text2">{a.lastPlan}</T>}
    </View>
  );
  const empty = q.isPending ? <ListLoading rows={7} label="Loading the activity" /> : q.isError ? <ErrorState compact what="The activity" error={q.error} retry={() => void q.refetch()} />
    : <EmptyState next={a.emptyNext} action={!a.any && run.kind === "paper" ? <Button kind="link" style={{ alignSelf: "center" }} go label="What the rule does" onPress={() => openPage("/rule")} /> : undefined}>{emptyText({ replay: run.kind === "replay", symbol, any: a.any })}</EmptyState>;
  const shown = q.isPending || (q.isError && !q.data) ? [] : a.shown;
  return (
    <Screen anchor="activity" fixed flush testID="activity">
      <FlatList data={shown} keyExtractor={(x, i) => `${x.r.kind}-${x.r.ts}-${i}`} renderItem={({ item }) => <Line s={item} open={setOpen} />} ListHeaderComponent={head} ListEmptyComponent={empty} accessibilityLabel={a.label}
        ListFooterComponent={<View style={{ gap: t.space[4] }}>
          {a.stale && shown.length > 0 && <View accessibilityLiveRegion="polite" style={{ gap: t.space[2] }}><T tone="text2">{"The activity can't be read again right now. These are the rows read before."}</T><Button label="Try again" onPress={a.reread} /></View>}
          {shown.length > 0 && <T size="cap" tone="text2" style={{ marginHorizontal: 2 }}>Times are yours. Tap a row for New York time.</T>}{q.hasNextPage && shown.length > 0 && <Button label={q.isFetchingNextPage ? "Loading…" : "Older"} busy={q.isFetchingNextPage} onPress={() => void q.fetchNextPage()} />}<Credit /></View>}
        onEndReachedThreshold={0.6} onEndReached={() => { if (filter === "all" && !symbol && q.hasNextPage && !q.isFetchingNextPage && !q.isFetchNextPageError) void q.fetchNextPage(); }}
        initialNumToRender={14} windowSize={9} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" showsVerticalScrollIndicator={false} contentContainerStyle={{ padding: t.space[4], paddingBottom: t.space[2] }}
        refreshControl={<RefreshControl refreshing={pulling} onRefresh={refresh} tintColor={t.c.text3} colors={[t.c.accent]} progressBackgroundColor={t.c.surface} />} />
      <DetailSheet row={open && (rows.find((r) => rowKey(r) === rowKey(open)) ?? open)} exps={a.exps} close={() => setOpen(null)} />
    </Screen>
  );
}
function Find({ value, set }: { value: string | null; set: (v: string | null) => void }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", minHeight: t.size.tap, width: value ? 160 : 112, borderWidth: 1, borderColor: t.c.control, borderRadius: t.radius.pill, paddingLeft: t.space[3] }}>
      <Icon d={FIND} size={14} stroke={2.4} color={t.c.text2} />
      <TextInput value={value ?? ""} onChangeText={set} placeholder="Stock" placeholderTextColor={t.c.text2} accessibilityLabel="Find a stock" autoCapitalize="characters" autoCorrect={false} spellCheck={false} returnKeyType="search" maxLength={12} maxFontSizeMultiplier={MAX_SCALE} keyboardAppearance={t.scheme}
        style={[fontBox, { flex: 1, minWidth: 0, minHeight: t.size.tap, paddingVertical: 0, paddingHorizontal: t.space[2], color: t.c.text, fontSize: t.type.sm, fontFamily: face("400") }]} />
      {value && <Press onPress={() => set(null)} accessibilityLabel={`Only ${value}: show every stock`} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}><Icon d="close" size={18} color={t.c.text2} /></Press>}
    </View>
  );
}
/** "20 open · $75,676.90 invested", as on the other two segments. */
function PortfolioCount() {
  const { run, overview } = useRunCtx(), v = usePortfolio(run, overview, "open", 0);
  return <T tone="text2">{v.countKnown ? `${v.count}${v.held ? ` · ${money(v.invested)} invested` : ""}` : "\u00a0"}</T>;
}
/** One row of its day's card: the day's heading stands above the first, the card closes under the last. */
const Line = memo(function Line({ s, open }: { s: Shown; open: (r: Row) => void }) {
  const t = useTheme(), { v } = s, first = s.day, C = 20;
  return (
    <View style={{ marginBottom: s.last ? t.space[4] : 0 }}>
      {first && <View style={{ marginBottom: t.space[3] }}><SectionHead count={first.sum ?? undefined}>{first.date}</SectionHead></View>}
      <View style={{ borderColor: t.c.line, borderLeftWidth: 1, borderRightWidth: 1, borderTopWidth: 1, borderBottomWidth: s.last ? 1 : 0, backgroundColor: t.c.surface, overflow: "hidden", borderTopLeftRadius: first ? C : 0, borderTopRightRadius: first ? C : 0, borderBottomLeftRadius: s.last ? C : 0, borderBottomRightRadius: s.last ? C : 0 }}>
        <StockRow symbol={s.symbol ?? ""} name={v.head} sub={s.line} onPress={() => open(s.r)} label={`${first ? `${first.date}. ` : ""}${v.head}. ${s.line}${v.value ? `. ${v.result ? "Result " : ""}${v.value}` : ""}. ${s.time}`}
          lead={s.symbol ? <SideTile symbol={s.symbol} side={s.side} size={40} /> : <CardChip icon={ICON[v.icon]} tone={s.tone ?? "grey"} />}
          end={<>{v.value ? v.result ? <Change v={v.valueTone === "gain" ? 1 : v.valueTone === "loss" ? -1 : 0}>{v.value}</Change> : <T size="sm" weight="600">{v.value}</T> : null}<T size="cap" tone="text2">{s.time}</T></>} />
      </View>
    </View>
  );
});
function DetailSheet({ row, exps, close }: { row: Row | null; exps: Experiment[]; close: () => void }) {
  const [last, setLast] = useState(row), r = row ?? last; // the words stay while the sheet leaves
  if (row && row !== last) setLast(row);
  const s = r ? sheetOf(r) : null;
  return (
    <Sheet open={row !== null} onClose={close} title={s?.title ?? ""} testID="activity-sheet">
      {r && s && (r.kind === "halt" ? <HaltBody h={r.h} /> : <Details s={s} exp={s.rule ? findExperiment(s.rule, exps) : null} close={close} />)}
    </Sheet>
  );
}
function Details({ s, exp, close }: { s: RowSheet; exp: Experiment | null; close: () => void }) {
  const t = useTheme(), go = (to: string) => { close(); router.push(to as never); };
  return (
    <>
      {exp && <ExpTag>{experimentView(exp).text}</ExpTag>}
      {s.text.map((p) => <T key={p.t} tone={p.muted ? "text2" : "text"}>{p.t}</T>)}
      {s.rows.length > 0 && <KvRows rows={s.rows} />}
      {s.list && <View style={{ gap: t.space[2] }}>
        {s.list.title && <T size="sm" weight="600" accessibilityRole="header">{s.list.title}</T>}
        {s.list.items.map(([b, text, m], i) => <View key={i} accessible style={{ flexDirection: "row", gap: t.space[2] }}><T size="sm" tone="text2">•</T><T size="sm" style={{ flex: 1 }}>{b ? <T size="sm" weight="600">{`${b} `}</T> : null}{text}<T size="sm" tone="text2">{` · ${m}`}</T></T></View>)}
      </View>}
      {s.closed && <Press accessibilityRole="link" accessibilityLabel={CLOSED_NOTE.join("")} onPress={() => go("/positions?show=closed")} style={{ minHeight: t.size.tap, justifyContent: "center" }}><T size="sm" tone="text2">{CLOSED_NOTE[0]}<T size="sm" tone="accent">{CLOSED_NOTE[1]}</T>{CLOSED_NOTE[2]}</T></Press>}
      {s.notes.map((n) => <T key={n.t} size="sm" tone="text2">{n.t}</T>)}
      {s.roomSignal !== null && <RoomBySignal signalId={s.roomSignal} close={close} />}
      {s.tradeId ? <Button full primary label="Full trade details" onPress={() => go(`/positions/${s.tradeId}`)} /> : null}
    </>
  );
}
