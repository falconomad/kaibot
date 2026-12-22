// Results (the web's pages/Results.tsx; figures and words: lib/useResults.ts): the week is the unit. The period is in the
// address, as on the web.
import { useQueryClient } from "@tanstack/react-query";
import { LinearGradient } from "expo-linear-gradient";
import { router, useLocalSearchParams } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { px } from "@kaibot/shared/fmt";
import { reasonText } from "@kaibot/shared/multiday";
import { SAME_NOTE, type Contribution, type Order, type PeriodKey, type Week, arrowMoney, arrowPct, span, wdm } from "@kaibot/shared/results";
import { RESULT_WORDS, type ResultsReady, shownTone, sm, sp, toneOf, tp, useHelpedHurt, useResults, weekName } from "@kaibot/shared/useResults";
import { RunBadges } from "../profiles/RunBadges";
import { useRunCtx } from "../run";
import { type Tone, useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { PotChart } from "../ui/PotChart";
import { Press } from "../ui/Press";
import { Rows, Row } from "../ui/Row";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { ErrorState } from "../ui/States";
import { Figure, type Size, T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { DownloadCard, StatementSheet } from "./Download";

const sign = (tone: string) => (tone === "gain" ? 1 : tone === "loss" ? -1 : 0);
/** A figure in its result's colour with the web's arrow; a flat one plain. */
const Fig = ({ tone, children, size = "md" }: { tone: string; children: string; size?: Size }) => (sign(tone) ? <Figure v={sign(tone)} size={size}>{children}</Figure> : <T size={size} weight="600">{children}</T>);

export function ResultsScreen() {
  const { run, overview } = useRunCtx(), t = useTheme(), qc = useQueryClient(), asked = useLocalSearchParams<{ period?: string }>().period;
  const pick: PeriodKey | null = asked === "week" || asked === "month" || asked === "run" ? asked : null;
  const [week, setWeek] = useState<Week | null>(null), [dl, setDl] = useState(false), r = useResults(run, overview, pick);
  const refresh = () => qc.refetchQueries({ type: "active" });
  const page = (body: ReactNode) => <Screen anchor="more" back={{ label: "More", to: "/more" }} tabs={false} title="Results" onRefresh={refresh} testID="results"><RunBadges run={run} />{body}</Screen>;
  if (r.state === "error") return page(<ErrorState what="The pot by day" error={r.series.error} retry={() => void r.series.refetch()} />);
  if (r.state === "loading") return page(<View accessible accessibilityRole="progressbar" accessibilityLabel="Loading results" style={{ gap: t.space[4] }}><Bar h={52} s="chip" /><Bar h={150} s="card" /><Bar h={220} s="card" />{[0, 1, 2].map((i) => <Bar key={i} h={64} s="box" />)}</View>);
  if (r.state === "empty") return page(<Card><T>{r.text}</T></Card>);
  const { fig, period, nOrders, orderQ } = r;
  return page(
    <>
      {r.ended && <Card><T>{r.ended}</T></Card>}
      {run.kind === "replay" && <T size="sm" tone="text2">{RESULT_WORDS.replay}</T>}
      <Periods r={r} pick={(k) => router.setParams({ period: k })} />
      <T size="sm" tone="text2" style={{ marginTop: -t.space[1], marginBottom: -t.space[2] }}>{period.label}</T>
      {!r.ps[1].enabled && <T size="sm" tone="text2">{RESULT_WORDS.short}</T>}
      <View accessibilityLabel="Figures" style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, overflow: "hidden" }}>
        <View style={{ flexDirection: "row" }}>
          <Tile tone={shownTone(fig.potPct)} label="Pot" value={sp(fig.potPct)} t={tp(fig.potPct)} sub={<Fig size="sm" tone={toneOf(fig.potUsd)}>{sm(fig.potUsd)}</Fig>} />
          <Tile left tone="spy" label="Same amount in SPY" value={fig.samePct === null ? "—" : sp(fig.samePct)} t={tp(fig.samePct)} hint={SAME_NOTE} sub={fig.sameUsd === null ? "not known for this run" : arrowMoney(fig.sameUsd)} /></View>
        <View style={{ flexDirection: "row", borderTopWidth: 1, borderTopColor: t.c.line }}>
          <Tile tone="blue" label="Below peak" value={r.below.value} t="flat" sub={r.below.sub} bar={r.below.bar} />
          <Tile left tone="violet" label="Orders" value={nOrders === null ? "—" : String(nOrders.sold + nOrders.bought)} t="flat" sub={nOrders === null ? (orderQ.isError ? "not loaded" : "loading")
            : <T size="sm" tone="text2"><T size="sm" weight="600" tone="accent">{`${nOrders.bought} bought`}</T>{" · "}<T size="sm" weight="600" tone="ai">{`${nOrders.sold} sold`}</T></T>} /></View>
      </View>
      <T size="sm">{r.cmp ? `${r.cmp} ` : ""}<T size="sm" tone="text2">{r.spyFull}</T></T>
      {r.gapNote && <T size="sm" tone="text2">{r.gapNote}</T>}
      <LinearGradient colors={[t.tone("blue").t, t.c.surface]} locations={[0, 0.7]} start={{ x: 0, y: 0 }} end={{ x: 0.8, y: 0.8 }} style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, padding: t.space[4] }}>
        {period.pts.length < 2 ? <T tone="text2">{RESULT_WORDS.oneClose}</T> : <PotChart {...r.chart} same={r.chart.data.every((d) => d.spyMatched !== undefined)} endLine={r.line} table />}
      </LinearGradient>
      <View style={{ gap: t.space[3] }}>
        <T weight="600" accessibilityRole="header">Week by week</T>
        {orderQ.isError && <ErrorState compact what="The orders of each week" error={orderQ.error} retry={() => void orderQ.refetch()} />}
        {orderQ.data && !orderQ.data.complete && <T size="sm" tone="text2">{RESULT_WORDS.partial}</T>}
        <Weeks rows={r.shownWeeks} loading={orderQ.isPending && !!r.runStart} open={setWeek} />
      </View>
      {r.paper && <HelpedHurt runId={run.id} r={r} />}
      <DownloadCard run={run} series={r.series.data} onOpen={() => setDl(true)} />
      <StatementSheet open={dl} onClose={() => setDl(false)} run={run} series={r.series.data} />
      <WeekSheet week={week} close={() => setWeek(null)} />
    </>,
  );
}
function Periods({ r, pick }: { r: ResultsReady; pick: (k: PeriodKey) => void }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel="Period" style={{ flexDirection: "row", gap: t.space[1], backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.pill, padding: t.space[1] }}>
      {r.ps.map((p) => { const on = p.key === r.key; return (
        <Press key={p.key} accessibilityRole="radio" accessibilityLabel={r.label[p.key]} accessibilityState={{ checked: on, selected: on, disabled: !p.enabled }} disabled={!p.enabled} onPress={() => { if (!on) { buzz("tick"); pick(p.key); } }}
          style={{ flexGrow: 1, flexShrink: 1, flexBasis: 0, minHeight: t.size.tap, paddingHorizontal: t.space[1], borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center", backgroundColor: on ? t.c.text : "transparent", opacity: p.enabled ? 1 : 0.45 }}>
          <T size="sm" weight="600" style={{ color: on ? t.c.bg : t.c.text2, textAlign: "center" }}>{r.label[p.key]}</T></Press>); })}
    </View>
  );
}
function Tile({ label, value, sub, t: tone10, tone, hint, left = false, bar = null }: { label: string; value: string; sub: ReactNode; t: string; tone: Tone; hint?: string; left?: boolean; bar?: number | null }) {
  const t = useTheme(), k = t.tone(tone);
  return (
    <LinearGradient colors={[k.f, k.t]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={{ flex: 1, minWidth: 0, borderLeftWidth: left ? 1 : 0, borderLeftColor: t.c.line }}>
      <View accessible accessibilityHint={hint} style={{ padding: t.space[4], gap: t.space[1] }}>
        <T size="sm" weight={tone === "spy" ? "600" : undefined} style={{ color: tone === "spy" ? t.c.sSpyInk : t.c.slate }}>{label}</T>
        <Fig size="lg" tone={tone10}>{value}</Fig>
        {typeof sub === "string" ? <T size="sm" style={{ color: t.c.slate }}>{sub}</T> : sub}
        {bar !== null && <View style={{ height: 6, marginTop: t.space[1], borderRadius: 3, backgroundColor: `${t.c.paper}80`, overflow: "hidden" }}><View style={{ height: 6, width: `${Math.min(1, Math.max(0, bar)) * 100}%`, backgroundColor: t.c.sea }} /></View>}
      </View>
    </LinearGradient>
  );
}
/** The result as a pill on a tinted row. */
export function ResultPill({ tone, children }: { tone: string; children: string }) {
  const t = useTheme(), s = sign(tone);
  return <View style={s ? { paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.pill, borderWidth: 1, borderColor: s > 0 ? t.c.gainLine : t.c.lossLine, backgroundColor: s > 0 ? t.c.gainTint : t.c.lossTint } : undefined}><Fig tone={tone}>{children}</Fig></View>;
}
function Weeks({ rows, loading, open }: { rows: Week[]; loading: boolean; open: (w: Week) => void }) {
  const t = useTheme();
  return (
    <Rows label="Weeks, newest first">
      {rows.map((w) => { const name = weekName(w, span(w.fig.from, w.fig.to)); return (
        <Row key={w.monday} tone={shownTone(w.fig.potPct)} onPress={() => open(w)} accessibilityLabel={`${name}: ${w.said}`} title={name} sub={<T size="sm" style={{ color: t.c.slate }}>{loading ? "Orders loading…" : w.sentence}</T>}
          end={<><ResultPill tone={tp(w.fig.potPct)}>{sp(w.fig.potPct)}</ResultPill><T size="sm" weight="600" style={{ color: t.c.sSpyInk }}>{`SPY ${arrowPct(w.fig.spyPct)}`}</T></>} />); })}
    </Rows>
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
        {w.orders.length ? <View accessibilityLabel="Orders this week">{w.orders.map((o, i) => <OrderLine key={o.key} o={o} first={!i} />)}</View> : <T tone="text3">{RESULT_WORDS.noOrders}</T>}
        <T size="sm" weight="600" accessibilityRole="header">Day by day</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[4], rowGap: t.space[2] }}>{w.days.map((d, i) => { const before = i ? w.days[i - 1].pot : w.prev?.pot ?? null, ch = before ? (d.pot / before - 1) * 100 : null; return (
          <View key={d.session} accessible style={{ flexDirection: "row", gap: t.space[1] }}><T>{wdm(d.session)}</T><Fig tone={tp(ch)}>{sp(ch)}</Fig></View>); })}</View>
        <Button kind="link" label="See these orders in Activity" onPress={() => { close(); router.navigate("/activity"); }} />
      </>}
    </Sheet>
  );
}
function HelpedHurt({ runId, r }: { runId: number; r: ResultsReady }) {
  const t = useTheme(), h = useHelpedHurt(runId, r), [all, setAll] = useState(false);
  return (
    <Card style={{ padding: t.space[5] }}>
      <T weight="600" accessibilityRole="header">What helped, what hurt</T><T size="sm" tone="text2">{RESULT_WORDS.helped}</T>
      {h.state === "error" ? <ErrorState compact what="What each stock added" error={h.failed.error} retry={() => void h.failed.refetch()} />
        : h.state === "loading" ? <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading"><Bar h={120} s="box" /></View>
        : h.state === "off" ? <T tone="text2">{h.text}</T> : h.state === "none" ? <T tone="text2">{RESULT_WORDS.noHold}</T> : <>
          <View style={{ flexDirection: "row", gap: t.space[4] }}><List title="What helped" rows={h.hh.helped} none="No stock gained in this period." /><List title="What hurt" rows={h.hh.hurt} none="No stock lost in this period." /></View>
          {h.hh.all.length > h.hh.helped.length + h.hh.hurt.length && <Button kind="link" label={all ? "Hide the list" : `See all ${h.hh.all.length} stocks`} onPress={() => setAll(!all)} />}
          {all && <View style={{ flexDirection: "row" }}><List title="Every stock" rows={h.hh.all} none="" /></View>}
          {h.rest && <T size="sm" tone="text2">{h.rest}</T>}</>}
    </Card>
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
