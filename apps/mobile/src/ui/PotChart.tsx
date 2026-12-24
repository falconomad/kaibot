// The pot chart as the web draws it on a phone (components/PotChart.tsx, compact): the pot, solid, against the dotted
// SPY line, in three views ($, %, Below peak). The legend above reads the point under the finger, or the last one; the
// scale at the right, the days under it, and the controls in one row at the foot. The line draws itself once per app
// start. The same paths come out of the same maths (packages/shared/src/chart.ts), and the words from the web's own file.
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { ScrollView, View } from "react-native";
import { GestureDetector } from "react-native-gesture-handler";
import Animated, { useAnimatedStyle, useSharedValue, withDelay, withTiming } from "react-native-reanimated";
import Svg, { Circle, Defs, Line, LinearGradient, Path, Stop } from "react-native-svg";
import { NAME } from "@kaibot/shared/brand";
import { type ChartView, VIEWS, belowText, changePct, chartGeometry, pctText } from "@kaibot/shared/chart";
import { ordersText } from "@kaibot/shared/chartwords";
import { day, money } from "@kaibot/shared/fmt";
import type { Curve } from "@kaibot/shared/model";
import { spyGapText } from "@kaibot/shared/marks";
import { missingNote, missingSessions } from "@kaibot/shared/sessions";
import { lastSpyExDividend, spyDividendNote } from "@kaibot/shared/spydividend";
import { useTheme } from "../theme";
import { Press } from "./Press";
import { Segmented } from "./Segmented";
import { T } from "./Text";
import { timing, useStill } from "./motion";
import { useScrub } from "./useScrub";

const EDGE = { t: 12, b: 6, l: 4 };
/** Room at the right for the scale's words: "$10,100" is wider than "+1.2%". */
const gutter = (data: Curve[], view: ChartView) => (view === "usd" ? Math.max(44, Math.round(String(Math.round(Math.max(...data.map((d) => d.pot), 1))).length * 8 + 18)) : 48);
const whole = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;
let drawnOnce = false;

export interface PotChartProps { data: Curve[]; start: number; /** below the running peak, per point: offers the Below peak view */ peaks?: number[]; endLine?: number | null; /** the dotted line is the same amount in SPY */ same?: boolean;
  /** where each line's change is measured from */ base?: { pot: number; spy: number; same?: number }; markers?: { session: string; label: string }[]; caption?: string | null; /** beside the view switch: the ranges */ controls?: ReactNode; height?: number;
  /** another benchmark than SPY: its legend and short name */ benchLabel?: { legend: string; short: string }; /** the sessions with orders: a mark under the plot, and a column in the table */ orderDays?: { session: string; sold: number; bought: number }[] | null; views?: boolean; /** offers "Show table" (Results; Home has no room for it) */ table?: boolean }

export function PotChart({ data, start, peaks, endLine = null, same = false, base, markers = [], caption, controls, height = 170, benchLabel, views = true, table = false, orderDays }: PotChartProps) {
  const t = useTheme(), still = useStill(), [w, setW] = useState(0), [pick, setView] = useState<ChartView>("usd"), [asTable, setTable] = useState(false), [note, setNote] = useState(false);
  const hasPeaks = !!peaks && peaks.length === data.length, view: ChartView = !views || (pick === "peak" && !hasPeaks) ? "usd" : pick;
  const right = gutter(data, view), PAD = useMemo(() => ({ ...EDGE, r: right }), [right]);
  const g = useMemo(() => (w > 0 && data.length > 1 ? chartGeometry({ data, start, view, peaks, endLine, same, base, width: w, height, pad: PAD }) : null), [w, data, start, view, peaks, endLine, same, base, height, PAD]);
  const { index, gesture } = useScrub(data.length, w, PAD.l, PAD.r);
  const [first] = useState(() => !drawnOnce && !still), open = useSharedValue(first ? 0 : 1);
  useEffect(() => { if (w > 0 && first) { drawnOnce = true; open.set(withDelay(120, withTiming(1, timing("draw")))); } }, [w, first, open]);
  const reveal = useAnimatedStyle(() => ({ width: open.get() * w }));
  const late = useAnimatedStyle(() => ({ opacity: open.get() < 1 ? Math.max(0, (open.get() - 0.8) * 5) : 1 }));
  if (data.length < 2)
    return (
      <View accessible style={{ minHeight: 140, justifyContent: "center", gap: t.space[1], padding: t.space[5], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row }}>
        <T size="sm" weight="600">No history yet</T><T size="sm" tone="text2">{"The line starts at the first close and runs next to the S&P 500 from the same start."}</T>
      </View>
    );
  const days = new Map((orderDays ?? []).map((o) => [o.session, o])), marks = data.some((d) => days.has(d.session));
  const last = data[data.length - 1], h = index !== null ? data[index] : null, i = index ?? data.length - 1;
  const spy = (d: Curve) => (same && d.spyMatched !== undefined ? d.spyMatched : d.spy);
  const from = { pot: base?.pot ?? start, spy: same ? base?.same ?? base?.pot ?? start : base?.spy ?? start };
  const bench = benchLabel ?? (same ? { legend: "Same amount in SPY", short: "Same in SPY" } : { legend: "SPY, same start", short: "SPY" });
  const below = peaks?.[i] ?? 0, exDiv = benchLabel ? null : lastSpyExDividend(data.slice(1).map((d) => d.session));
  const gap = missingNote(missingSessions(data.filter((d) => !d.live).map((d) => d.session)), day), spyGap = benchLabel ? null : spyGapText(data.filter((d) => d.spyMissing).length);
  const top = g?.ticks.at(-1), far = (g?.ticks ?? []).filter((k) => top && k.y - top.y > height * 0.15), low = far.find((k) => k.v === (view === "usd" ? start : 0)) ?? far[0], px = (k: number) => PAD.l + (k / (data.length - 1)) * (w - PAD.l - PAD.r);
  const said = view === "peak" ? `Pot ${belowText(peaks?.at(-1) ?? 0)}${endLine ? `; the rule ends at ${Number(endLine.toFixed(1))}% below peak` : ""}`
    : view === "pct" ? `Pot ${pctText((last.pot / from.pot - 1) * 100)} versus ${bench.short} ${pctText((spy(last) / from.spy - 1) * 100)}` : `Pot ${money(last.pot)} versus ${bench.short} ${money(spy(last))}`;
  /** Home: one legend line in per cent; under the finger the day and the dollars */
  const brief = !table, tight = w < (same ? 345 : 310), changed = h ? markers.find((m) => data.findIndex((d) => d.session >= m.session) === i)?.label : undefined;
  const line = view === "peak" ? t.c.sDown : t.c.sPot;
  const yAt = (k: number) => { if (!g) return 0; const v = view === "peak" ? -(peaks?.[k] ?? 0) : view === "pct" ? (data[k].pot / from.pot - 1) * 100 : data[k].pot; return PAD.t + (1 - (v - g.lo) / (g.hi - g.lo)) * (height - PAD.t - PAD.b); };
  return (
    <View style={{ gap: t.space[2] }}>
      {/* the legend always holds the end values, so nothing under it moves; a finger's day lies over it, and over the caption when it takes two lines */}
      <View style={{ zIndex: 1 }}>
        <View testID="chart-legend" accessibilityElementsHidden={!!h} importantForAccessibility={h ? "no-hide-descendants" : "auto"} style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[brief ? 4 : 5], rowGap: t.space[1], opacity: h ? 0 : 1 }}>
          <Key colour={line}>{view === "peak" ? <T size="sm" tone="text2">{NAME} <T size="sm" weight="600">{belowText(peaks?.at(-1) ?? 0)}</T>{endLine ? ` · ends the rule at ${Number(endLine.toFixed(1))}%` : ""}</T>
            : brief ? <T size="sm" tone="text2">{NAME} <T size="sm" weight="600">{changePct(last.pot, from.pot)}</T></T>
            : <T size="sm" tone="text2">{NAME} <T size="sm" weight="600">{whole(last.pot)}</T> {changePct(last.pot, from.pot)}</T>}</Key>
          {view !== "peak" && <Key colour={t.c.sSpy} dotted>{brief ? <T size="sm" style={{ color: t.c.sSpyInk }}>{tight ? bench.short : bench.legend} <T size="sm" weight="600">{changePct(spy(last), from.spy)}</T></T> : <T size="sm" style={{ color: t.c.sSpyInk }}>{bench.legend}{last.spyClose ? " (last close)" : ""} <T size="sm" weight="600">{whole(spy(last))}</T> {changePct(spy(last), from.spy)}</T>}</Key>}
        </View>
        {h && <View testID="chart-read" style={{ position: "absolute", top: 0, left: 0, right: 0, minHeight: "100%", flexDirection: "row", flexWrap: "wrap", columnGap: t.space[4], rowGap: t.space[1], backgroundColor: t.c.surface }}>
          <T size="sm" weight="600">{day(h.session)}{changed && w >= 300 ? <T size="sm" weight="600" tone="ai">{` · ${changed}`}</T> : null}</T>
          <Key colour={line}><T size="sm" tone="text2">{NAME} <T size="sm" weight="600">{view === "peak" ? belowText(below) : whole(h.pot)}</T></T></Key>
          {view !== "peak" && <Key colour={t.c.sSpy} dotted><T size="sm" style={{ color: t.c.sSpyInk }}>{bench.short} <T size="sm" weight="600">{whole(spy(h))}</T></T></Key>}
        </View>}
      </View>
      {orderDays !== undefined && <T size="sm" tone="text2">{`▲ ${h && days.has(h.session) ? `Orders · ${ordersText(days.get(h.session)!)}` : orderDays && !marks ? "Weekly orders: none" : "Weekly orders"}`}</T>}
      {caption !== null && caption !== undefined && <T size="cap" tone="text2">{caption || "\u00a0"}</T>}
      {exDiv && (note ? <T size="cap" tone="text2">{spyDividendNote(exDiv, day)}</T>
        : <Press onPress={() => setNote(true)} accessibilityLabel="SPY paid a dividend in this view. Show the note" hitSlop={8} style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], minHeight: 28, alignSelf: "flex-start" }}>
          <View style={{ width: 18, height: 18, borderRadius: 9, borderWidth: 1, borderColor: t.c.lineStrong, alignItems: "center", justifyContent: "center" }}><T maxFontSizeMultiplier={1} style={{ fontSize: 12, lineHeight: 15 }} tone="text2">i</T></View><T size="cap" tone="text2">SPY paid a dividend in this view</T></Press>)}
      {gap && <T size="cap" tone="text2">{gap}</T>}
      {spyGap && <T size="cap" tone="text2">{`${spyGap}.`}</T>}
      {asTable ? <Table data={data} spy={spy} bench={bench.legend} peaks={hasPeaks ? peaks : undefined} /> : (
        <>
          <GestureDetector gesture={gesture}>
            <View accessible accessibilityRole="image" accessibilityLabel={`${said} at the end${markers.length ? `; ${markers.length} settings change${markers.length === 1 ? "" : "s"} marked` : ""}`} onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ height }}>
              {g && (
                <>
                  <Svg width={w} height={height} style={{ position: "absolute" }}>
                    {g.ticks.map((k) => <Line key={k.v} x1={PAD.l} x2={w - PAD.r} y1={k.y} y2={k.y} stroke={t.c.line} strokeWidth={0.5} strokeDasharray="2 3" />)}
                    <Line x1={PAD.l} x2={w - PAD.r} y1={g.zeroY} y2={g.zeroY} stroke={t.c.lineStrong} strokeWidth={1} />
                    {markers.map((m) => { const k = data.findIndex((d) => d.session >= m.session); return k > 0 ? <Line key={m.session + m.label} x1={px(k)} x2={px(k)} y1={PAD.t} y2={height - PAD.b} stroke={t.c.ai} strokeWidth={1} strokeDasharray="4 4" /> : null; })}
                    {g.endY !== null && <Line x1={PAD.l} x2={w - PAD.r} y1={g.endY} y2={g.endY} stroke={t.c.lossLine} strokeWidth={1} />}
                  </Svg>
                  <Animated.View style={[{ position: "absolute", left: 0, top: 0, bottom: 0, overflow: "hidden" }, reveal]}>
                    <Svg width={w} height={height}>
                      <Defs><LinearGradient id="pot" x1="0" y1="0" x2="0" y2="1"><Stop offset="0" stopColor={t.c.sPot} stopOpacity={0.34} /><Stop offset="1" stopColor={t.c.sPot} stopOpacity={0.02} /></LinearGradient></Defs>
                      <Path d={g.area} fill={view === "peak" ? t.c.sDown : "url(#pot)"} fillOpacity={view === "peak" ? 0.24 : 1} />
                      {g.spy ? <Path d={g.spy} stroke={t.c.sSpy} strokeWidth={1.5} strokeDasharray="0.1 5" strokeLinecap="round" strokeLinejoin="round" fill="none" /> : null}
                      <Path d={g.pot} stroke={line} strokeWidth={view === "peak" ? 2 : 2.5} strokeLinejoin="round" strokeLinecap="round" fill="none" />
                      {h && <><Line x1={px(i)} x2={px(i)} y1={PAD.t} y2={height - PAD.b} stroke={t.c.stale} strokeWidth={1} strokeDasharray="3 3" /><Circle cx={px(i)} cy={yAt(i)} r={5} fill={line} stroke={t.c.surface} strokeWidth={2} /></>}
                    </Svg>
                  </Animated.View>
                  {view !== "peak" && g.last && !h && <Animated.View style={[{ position: "absolute", left: g.last.x - 9, top: g.last.y - 9, width: 18, height: 18, borderRadius: 9, borderWidth: 1.5, borderColor: `${t.c.live}59`, alignItems: "center", justifyContent: "center" }, late]}><View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.live }} /></Animated.View>}
                  {top && <T size="cap" tone="text2" maxFontSizeMultiplier={1.1} style={{ position: "absolute", right: 0, top: top.y - 9 }}>{top.label}</T>}
                  {low && low !== top && <T size="cap" tone="text2" maxFontSizeMultiplier={1.1} style={{ position: "absolute", right: 0, top: low.y - 9 }}>{low.label}</T>}
                </>
              )}
            </View>
          </GestureDetector>
          {marks && g && <Svg width={w} height={9} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">{data.map((d, k) => (days.has(d.session) ? <Path key={d.session} d={`M${px(k)},1 l4,7 h-8 z`} fill={t.c.slate} /> : null))}</Svg>}
          <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", justifyContent: "space-between", paddingRight: right - t.space[2] }}><T size="cap" tone="text2">{day(data[0].session)}</T><T size="cap" tone="text2">{last.live ? "now" : day(last.session)}</T></View>
        </>
      )}
      {(views || controls || table) && <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: t.space[1] }}>
        {views && <Segmented dense label="Chart view" items={VIEWS.filter(([k]) => k !== "peak" || hasPeaks)} value={view} onChange={setView} />}{controls}
        {table && <Press face="raised" onPress={() => setTable(!asTable)} style={{ minHeight: t.size.tap, justifyContent: "center", paddingHorizontal: t.space[3], borderRadius: t.radius.pill }}><T size="sm" weight="600">{asTable ? "Show chart" : "Show table"}</T></Press>}
      </View>}
    </View>
  );
}
function Key({ colour, dotted = false, children }: { colour: string; dotted?: boolean; children: ReactNode }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], flexShrink: 1 }}>
      <Svg width={18} height={4} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><Line x1={1.5} x2={16.5} y1={2} y2={2} stroke={colour} strokeWidth={dotted ? 3 : 2.5} strokeDasharray={dotted ? "0.1 5" : undefined} strokeLinecap="round" /></Svg>{children}
    </View>
  );
}
function Table({ data, spy, bench, peaks }: { data: Curve[]; spy: (d: Curve) => number; bench: string; peaks?: number[] }) {
  const t = useTheme(), cell = { flex: 1, textAlign: "right" as const };
  return (
    <ScrollView nestedScrollEnabled style={{ maxHeight: 260 }} accessibilityLabel="Pot and SPY by session">
      <View style={{ flexDirection: "row", gap: t.space[2], paddingVertical: t.space[2] }}><T size="cap" tone="text2" style={{ flex: 1 }}>Session</T><T size="cap" tone="text2" style={cell}>Pot</T><T size="cap" tone="text2" style={cell}>{bench}</T>{peaks && <T size="cap" tone="text2" style={cell}>Below peak</T>}</View>
      {data.map((d, i) => <View key={d.session} accessible style={{ flexDirection: "row", gap: t.space[2], paddingVertical: t.space[2], borderTopWidth: 1, borderTopColor: t.c.line }}>
        <T size="cap" style={{ flex: 1 }}>{day(d.session)}</T><T size="cap" style={cell}>{money(d.pot)}</T><T size="cap" style={cell}>{money(spy(d))}</T>{peaks && <T size="cap" style={cell}>{`${Number(peaks[i].toFixed(1))}%`}</T>}</View>)}
    </ScrollView>
  );
}
