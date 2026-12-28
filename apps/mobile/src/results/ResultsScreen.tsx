// Results (the web's pages/Results.tsx; figures and words: lib/useResults.ts): the week is the unit. The period is in the
// address, as on the web.
import { openPage } from "@/openPage";
import { useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { px } from "@kaibot/shared/fmt";
import { reasonText } from "@kaibot/shared/multiday";
import { SAME_NOTE, type Contribution, type Order, type PeriodKey, type Week, arrowPct, span, wdm } from "@kaibot/shared/results";
import { RESULT_WORDS, type ResultsReady, sm, sp, toneOf, tp, useHelpedHurt, useResults, weekBars, weekName } from "@kaibot/shared/useResults";
import { RunBadges } from "../profiles/RunBadges";
import { useRunCtx } from "../run";
import { INFO } from "../home/Notes";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { FactStrip, ListCard, ListRow, Note, SectionHead } from "../ui/Cards";
import { PotChart } from "../ui/PotChart";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { Bar, Ghost, Kept } from "../ui/Skeleton";
import { ErrorState } from "../ui/States";
import { groove } from "../ui/soft";
import { Figure, MAX_SCALE, type Size, T } from "../ui/Text";
import { buzz, face } from "../ui/platform";
import { DownloadCard } from "./Download";

const sign = (tone: string) => (tone === "gain" ? 1 : tone === "loss" ? -1 : 0);
/** A figure in its result's colour with the web's arrow; a flat one plain. */
const Fig = ({ tone, children, size = "md" }: { tone: string; children: string; size?: Size }) => (sign(tone) ? <Figure v={sign(tone)} size={size}>{children}</Figure> : <T size={size} weight="600">{children}</T>);

export function ResultsScreen() {
  const { run, overview, overviewError, retryOverview } = useRunCtx(), t = useTheme(), qc = useQueryClient(), asked = useLocalSearchParams<{ period?: string }>().period;
  const pick: PeriodKey | null = asked === "week" || asked === "month" || asked === "run" ? asked : null;
  const [monday, setMonday] = useState<string | null>(null), r = useResults(run, overview, pick);
  const refresh = () => qc.refetchQueries({ type: "active" });
  const page = (body: ReactNode) => <Screen anchor="more" back={{ label: "More", to: "/more" }} tabs={false} title="Results" onRefresh={refresh} testID="results"><RunBadges run={run} />{body}</Screen>;
  if (r.state === "error") return page(<ErrorState what="The pot by day" error={r.series.error} retry={() => void r.series.refetch()} />);
  if (overviewError) return page(<ErrorState what="The run overview" error={overviewError} retry={retryOverview} />); // W11-7: Home's card; without the overview the page would load for ever
  if (r.state === "loading") return page(<View accessible accessibilityRole="progressbar" accessibilityLabel="Loading results" style={{ gap: t.space[4] }}><Bar h={52} s="chip" /><Bar h={440} s="card" /><Bar h={132} s="card" /><Bar h={200} s="card" /></View>);
  if (r.state === "empty") return page(<Card><T>{r.text}</T></Card>);
  const { fig, period, orderQ } = r, week = r.shownWeeks.find((w) => w.monday === monday) ?? null; // its orders may come while the sheet is open
  return page(
    <>
      {r.ended && <Card><T>{r.ended}</T></Card>}
      {run.kind === "replay" && <T size="sm" tone="text2">{RESULT_WORDS.replay}</T>}
      <Periods r={r} pick={(k) => router.setParams({ period: k })} />
      {!r.ps[1].enabled && <Note>{RESULT_WORDS.short}</Note>}
      <Card style={{ borderRadius: 20, padding: 14 }}>
        <View accessible accessibilityLabel={`${period.label}. Pot ${sp(fig.potPct)}, ${sm(fig.potUsd)}`}>
          <T size="cap" tone="text2">{period.label}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: t.space[2] }}>
            <T maxFontSizeMultiplier={MAX_SCALE} style={{ fontSize: 40, lineHeight: 48, letterSpacing: -0.8, fontFamily: face("700"), color: colour(t, tp(fig.potPct)) }}>{sp(fig.potPct)}</T><T weight="600">{sm(fig.potUsd)}</T></View>
        </View>
        {period.pts.length < 2 ? <T tone="text2">{RESULT_WORDS.oneClose}</T> : <PotChart {...r.chart} same={r.chart.data.every((d) => d.spyMatched !== undefined)} endLine={r.line} table />}
      </Card>
      <View accessibilityHint={SAME_NOTE} style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: 20, overflow: "hidden", backgroundColor: t.c.surface }}>
        <View style={{ marginTop: -1 }}><FactStrip facts={r.facts} /></View>
        <T size="cap" tone="text2" style={{ padding: 14, borderTopWidth: 1, borderTopColor: t.c.line }}>{[r.same, r.cmp, r.spyFull, r.gapNote].filter(Boolean).join(" ")}</T>
      </View>
      <View style={{ gap: t.space[3] }}>
        <SectionHead>Week by week</SectionHead>
        {orderQ.isError && <ErrorState compact what="The orders of each week" error={orderQ.error} retry={() => void orderQ.refetch()} />}
        {orderQ.data && !orderQ.data.complete && <Note>{RESULT_WORDS.partial}</Note>}
        <Weeks rows={r.shownWeeks} loading={r.facts.some((f) => f.wait)} open={(w) => setMonday(w.monday)} />
      </View>
      {/* the files come after what stands above them, as on the web */}
      {r.paper ? <HelpedHurt runId={run.id} r={r}><DownloadCard run={run} series={r.series.data} /></HelpedHurt> : <DownloadCard run={run} series={r.series.data} />}
      <WeekSheet week={week} close={() => setMonday(null)} />
    </>,
  );
}
function Periods({ r, pick }: { r: ResultsReady; pick: (k: PeriodKey) => void }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel="Period" style={groove(t)}>
      {r.ps.map((p) => { const on = p.key === r.key; return (
        <Press key={p.key} face={on ? "thumb" : undefined} accessibilityRole="radio" accessibilityLabel={r.label[p.key]} accessibilityState={{ checked: on, selected: on, disabled: !p.enabled }} disabled={!p.enabled} onPress={() => { if (!on) { buzz("tick"); pick(p.key); } }}
          style={{ flexGrow: 1, flexShrink: 1, flexBasis: 0, minHeight: t.size.tap, paddingHorizontal: t.space[1], borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center", opacity: p.enabled ? 1 : 0.45 }}>
          <T size="sm" weight="600" style={{ color: on ? t.c.text : t.c.text2, textAlign: "center" }}>{r.label[p.key]}</T></Press>); })}
    </View>
  );
}
/** The result as a pill. */
export function ResultPill({ tone, children }: { tone: string; children: string }) {
  const t = useTheme(), s = sign(tone);
  return <View style={s ? { paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.pill, borderWidth: 1, borderColor: s > 0 ? t.c.gainLine : t.c.lossLine, backgroundColor: s > 0 ? t.c.gainTint : t.c.lossTint } : undefined}><Fig tone={tone}>{children}</Fig></View>;
}
const colour = (t: ReturnType<typeof useTheme>, tone: string) => (tone === "gain" ? t.c.gain : tone === "loss" ? t.c.loss : t.c.text);
/** Each week with two bars, the pot and SPY, on one scale for the whole list. */
function Weeks({ rows, loading, open }: { rows: Week[]; /** the orders are on their way */ loading: boolean; open: (w: Week) => void }) {
  const t = useTheme(), bars = weekBars(rows);
  const bar = (share: number, c: string) => <View style={{ width: `${share * 100}%`, height: 5, borderRadius: 3, backgroundColor: c }} />;
  return (
    <ListCard label="Weeks, newest first">
      {rows.map((w) => { const name = weekName(w, span(w.fig.from, w.fig.to)), b = bars.get(w.monday)!; return (
        <ListRow key={w.monday} chevron={false} onPress={() => open(w)} label={`${name}: ${w.said}`} title={name} sub={loading ? <View><Ghost size="cap">{"2 sold · 2 bought"}</Ghost><T size="cap">{" "}</T></View> : <Kept size="cap" room={"\u00a0\n\u00a0"}>{w.sentence}</Kept>}
          end={<View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><View style={{ width: 44, gap: t.space[1] }}>{bar(b.pot, colour(t, tp(w.fig.potPct)))}{bar(b.spy, t.c.sSpy)}</View>
            <View style={{ minWidth: 74, alignItems: "flex-end" }}><Fig size="sm" tone={tp(w.fig.potPct)}>{sp(w.fig.potPct)}</Fig><T size="cap" tone="text2">{`SPY ${arrowPct(w.fig.spyPct)}`}</T></View></View>} />); })}
    </ListCard>
  );
}
function OrderLine({ o, first }: { o: Order; first: boolean }) {
  const t = useTheme(), sold = o.side === "sell";
  return (
    <View accessible style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: t.space[3], rowGap: t.space[1], paddingVertical: t.space[2], borderTopWidth: first ? 0 : 1, borderTopColor: t.c.line }}>
      <T tone="text2" style={{ minWidth: 64 }}>{sold ? (o.stop ? "Stop-out" : "Sold") : "Bought"}</T><T weight="600">{o.symbol}</T>
      <T tone="text2">{`${Number(o.qty.toFixed(4))} share${o.qty === 1 ? "" : "s"} at ${px(o.avgPx)}${o.qty > 1 ? " avg" : ""}`}</T>
      {sold && o.reason ? <T tone="text2">{reasonText(o.reason)}</T> : null}
      {sold && <View style={{ marginLeft: "auto" }}><Fig tone={toneOf(o.pnl)}>{sm(o.pnl)}</Fig></View>}
    </View>
  );
}
function WeekSheet({ week, close }: { week: Week | null; close: () => void }) {
  const t = useTheme(), [last, setLast] = useState(week), w = week ?? last; // the words stay while the sheet leaves
  if (week && week !== last) setLast(week);
  const days = w ? [...new Set(w.orders.map((o) => o.session))] : [];
  return (
    <Sheet open={!!week} onClose={close} title={w ? span(w.fig.from, w.fig.to) : ""} testID="week-sheet">
      {w && <>
        <T>{`Pot ${arrowPct(w.fig.potPct)} · SPY ${arrowPct(w.fig.spyPct)}${w.fig.samePct !== null ? ` · Same in SPY ${arrowPct(w.fig.samePct)}` : ""}`}</T>
        {days.length > 0 && <T tone="text2">{`Orders filled ${days.map(wdm).join(", ")}`}</T>}
        {w.orders.length ? <View accessibilityLabel="Orders this week">{w.orders.map((o, i) => <OrderLine key={o.key} o={o} first={!i} />)}</View> : <T tone="text3">{w.sentence}</T>}
        <T size="sm" weight="600" accessibilityRole="header">Day by day</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[4], rowGap: t.space[2] }}>{w.days.map((d, i) => { const before = i ? w.days[i - 1].pot : w.prev?.pot ?? null, ch = before ? (d.pot / before - 1) * 100 : null; return (
          <View key={d.session} accessible style={{ flexDirection: "row", gap: t.space[1] }}><T>{wdm(d.session)}</T><Fig tone={tp(ch)}>{sp(ch)}</Fig></View>); })}</View>
        <Button kind="link" label="See these orders in Activity" onPress={() => { close(); openPage("/activity?symbol="); }} />
      </>}
    </Sheet>
  );
}
function HelpedHurt({ runId, r, children }: { runId: number; r: ResultsReady; children: ReactNode }) {
  const t = useTheme(), h = useHelpedHurt(runId, r), [all, setAll] = useState(false);
  return (
    <><View style={{ gap: t.space[3] }}>
      <SectionHead>What helped, what hurt</SectionHead>
      {h.state === "error" ? <ErrorState compact what="What each stock added" error={h.failed.error} retry={() => void h.failed.refetch()} />
        : h.state === "loading" ? <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading"><Bar h={120} s="box" /></View>
        : h.state === "off" ? <ListCard><ListRow icon={INFO} title="Not shown yet" sub={h.text} /></ListCard> : h.state === "none" ? <ListCard><ListRow icon={INFO} title="Nothing yet" sub={RESULT_WORDS.noHold} /></ListCard> : <Card style={{ borderRadius: 20 }}>
          <View style={{ flexDirection: "row", gap: t.space[4] }}><List title="What helped" rows={h.hh.helped} none="No stock gained in this period." /><List title="What hurt" rows={h.hh.hurt} none="No stock lost in this period." /></View>
          {h.hh.all.length > h.hh.helped.length + h.hh.hurt.length && <Button kind="link" label={all ? "Hide the list" : `See all ${h.hh.all.length} stocks`} onPress={() => setAll(!all)} />}
          {all && <View style={{ flexDirection: "row" }}><List title="Every stock" rows={h.hh.all} none="" /></View>}
          <T size="cap" tone="text2">{`${RESULT_WORDS.helped}${h.rest ? ` ${h.rest}` : ""}`}</T></Card>}
    </View>{h.shown && children}</>
  );
}
function List({ title, rows, none }: { title: string; rows: Contribution[]; none: string }) {
  const t = useTheme();
  return (
    <View style={{ flex: 1, minWidth: 0 }}>
      <T size="sm" weight="600" accessibilityRole="header" style={{ marginVertical: t.space[2] }}>{title}</T>
      {rows.length ? rows.map((c, i) => (
        <View key={c.symbol} accessible style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: t.space[2], rowGap: t.space[1], paddingVertical: t.space[2], borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>
          <T weight="600">{c.symbol}{c.state === "sold" ? <T tone="text2"> sold</T> : null}</T><View style={{ marginLeft: "auto" }}><Fig tone={toneOf(c.usd)}>{sm(c.usd)}</Fig></View>{c.pct !== null && <T tone="text2">{arrowPct(c.pct)}</T>}
        </View>)) : <T tone="text2">{none}</T>}
    </View>
  );
}
