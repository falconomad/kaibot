// A rule's test as a chart (the web's ResultChart, on the shared geometry): the rule and the same amount in SPY from 100, and
// under them how far the rule was below its peak. A finger on it, or the slider below, reads one day. Only what the test sent.
import { useMemo, useState } from "react";
import { View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Svg, { Circle, G, Line, Path, Rect, Text as SvgText } from "react-native-svg";
import { dateWord } from "@kaibot/shared/fmt";
import { RESULT_BOX, type ResultPoint, indexFrom, pct, resultGeometry, yearMarks, yearRows } from "@kaibot/shared/resultChart";
import { useTheme } from "../theme";
import { Slider } from "../ui/Slider";
import { T } from "../ui/Text";
import { buzz, face } from "../ui/platform";
import { Note } from "./parts";

const { h: H, s: S, m: M } = RESULT_BOX;
export function ResultChart({ series: s, unseenFrom = null, frozenOn = null }: { series: ResultPoint[]; unseenFrom?: string | null; frozenOn?: string | null }) {
  const t = useTheme(), [W, setW] = useState(0), [hover, setHover] = useState<number | null>(null);
  // the unseen prices usually start after the series: a band at the right end stands for them, with no line in it
  const after = !!unseenFrom && s.length > 1 && unseenFrom.slice(0, 10) > s[s.length - 1].d.slice(0, 10);
  const band = after ? Math.max(64, Math.round((W - M.l - M.r) * 0.16)) : 0, R = M.r + band, n = s.length - 1, at = hover ?? n;
  const g = useMemo(() => resultGeometry(s, Math.max(W, 200), R), [s, W, R]), years = useMemo(() => yearRows(s), [s]), marks = useMemo(() => yearMarks(s), [s]);
  const ui = indexFrom(s, unseenFrom), fi = indexFrom(s, frozenOn);
  const read = (x: number) => { const i = Math.min(n, Math.max(0, Math.round(((x - M.l) / Math.max(1, W - M.l - R)) * n))); if (i !== hover) { if (hover === null) buzz("tick"); setHover(i); } };
  const scrub = Gesture.Pan().runOnJS(true).activeOffsetX([-6, 6]).failOffsetY([-14, 14]).onStart((e) => read(e.x)).onUpdate((e) => read(e.x)).onFinalize(() => setHover(null));
  const press = Gesture.LongPress().runOnJS(true).minDuration(150).onStart((e) => read(e.x)).onFinalize(() => setHover(null));
  const words = { fontSize: 12, fontFamily: face("400") } as const;
  const end = `From 100 at the start: the rule ends at ${g.rule[n].toFixed(0)}, the same amount in SPY at ${g.spy[n].toFixed(0)}.${ui !== null ? ` Shaded from ${dateWord(s[ui].d)}: the prices this test kept unseen.` : after ? ` Prices from ${dateWord(unseenFrom!)} on were kept unseen by this test and are not drawn.` : ""} Below: how far the rule was below its peak, deepest ${g.ddMax.toFixed(1)}%.`;
  const mid = W - R + 6 + (band - 6) / 2, left = ui !== null && g.xs(ui) > W - M.r - 96;
  return (
    <View style={{ gap: t.space[2] }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[3], minHeight: 24 }}>
        <T size="sm" weight="600">{hover !== null ? dateWord(s[at].d) : "At the end"}</T><Key colour={t.c.sPot} words={`rule ${g.rule[at].toFixed(0)}`} /><Key colour={t.c.sSpy} dashed words={`same in SPY ${g.spy[at].toFixed(0)}`} />
        <T size="cap" tone="text2">{g.dd[at] < 0.05 ? "at its peak" : `${g.dd[at].toFixed(1)}% below peak`}</T>
      </View>
      <GestureDetector gesture={Gesture.Race(scrub, press)}>
        <View accessible accessibilityRole="image" accessibilityLabel={end} onLayout={(e) => setW(Math.round(e.nativeEvent.layout.width))} style={{ height: H + S }}>
          {W > 0 && <Svg width={W} height={H + S}>
            {ui !== null && <G><Rect x={g.xs(ui)} y={M.t} width={Math.max(0, W - M.r - g.xs(ui))} height={H - M.t - M.b} fill={t.c.surface2} /><Line x1={g.xs(ui)} x2={g.xs(ui)} y1={M.t} y2={H - M.b} stroke={t.c.text} />
              <SvgText {...words} x={g.xs(ui) + (left ? -4 : 4)} y={M.t + 12} textAnchor={left ? "end" : "start"} fill={t.c.text}>kept unseen →</SvgText></G>}
            {band > 0 && <G><Rect x={W - R + 6} y={M.t} width={band - 6} height={H - M.t - M.b} fill={t.c.surface2} stroke={t.c.lineStrong} strokeDasharray="3 3" />
              <SvgText {...words} x={mid} y={M.t + 16} textAnchor="middle" fill={t.c.text}>kept</SvgText><SvgText {...words} x={mid} y={M.t + 30} textAnchor="middle" fill={t.c.text}>unseen</SvgText><SvgText {...words} x={mid} y={H - 6} textAnchor="middle" fill={t.c.text2}>{`from ${unseenFrom!.slice(0, 4)}`}</SvgText></G>}
            {fi !== null && <G><Line x1={g.xs(fi)} x2={g.xs(fi)} y1={M.t} y2={H - M.b} stroke={t.c.text} strokeDasharray="4 3" /><SvgText {...words} x={g.xs(fi) - 4} y={M.t + 26} textAnchor="end" fill={t.c.text}>frozen</SvgText></G>}
            {[g.hi, g.lo].map((v, k) => <G key={k}><Line x1={M.l} x2={W - M.r} y1={g.ys(v)} y2={g.ys(v)} stroke={t.c.line} strokeWidth={0.5} strokeDasharray="2 3" /><SvgText {...words} x={M.l - 6} y={g.ys(v) + 4} textAnchor="end" fill={t.c.text2}>{v.toFixed(0)}</SvgText></G>)}
            {g.lo < 100 && g.hi > 100 && <Line x1={M.l} x2={W - M.r} y1={g.ys(100)} y2={g.ys(100)} stroke={t.c.lineStrong} />}
            {marks.map((m) => <G key={m.label}><Line x1={g.xs(m.i)} x2={g.xs(m.i)} y1={H - M.b} y2={H - M.b + 4} stroke={t.c.lineStrong} /><SvgText {...words} x={g.xs(m.i)} y={H - 6} textAnchor="middle" fill={t.c.text2}>{m.label}</SvgText></G>)}
            <Path d={g.path(g.spy)} fill="none" stroke={t.c.sSpy} strokeWidth={2} strokeDasharray="2 4" strokeLinecap="round" /><Path d={g.path(g.rule)} fill="none" stroke={t.c.sPot} strokeWidth={2} strokeLinejoin="round" />
            <Path d={g.strip} fill={t.c.surface2} stroke={t.c.lineStrong} />
            <SvgText {...words} x={Math.min(Math.max(g.xs(g.deepest), M.l + 44), W - R - 44)} y={g.top + g.depth + 16} textAnchor="middle" fill={t.c.text2}>deepest fall</SvgText>
            {hover !== null && <G><Line x1={g.xs(hover)} x2={g.xs(hover)} y1={M.t} y2={g.top + g.depth} stroke={t.c.text3} strokeDasharray="3 3" /><Circle cx={g.xs(hover)} cy={g.ys(g.rule[hover])} r={4} fill={t.c.sPot} stroke={t.c.surface} strokeWidth={2} /><Circle cx={g.xs(hover)} cy={g.ys(g.spy[hover])} r={4} fill={t.c.sSpy} stroke={t.c.surface} strokeWidth={2} /></G>}
          </Svg>}
        </View>
      </GestureDetector>
      {s.length > 1 && <Slider label="Read the chart at a day" value={at} min={0} max={n} colour={t.c.sPot} say={`${dateWord(s[at].d)}: rule ${g.rule[at].toFixed(0)}, the same in SPY ${g.spy[at].toFixed(0)}`} onChange={setHover} />}
      <Note>{`From 100 at the start · blue: the rule · dotted: the same amount in SPY · grey: below its peak${s.length > 1 ? ` · ${dateWord(s[0].d)} to ${dateWord(s[n].d)}` : ""}${ui !== null ? ` · shaded: kept unseen from ${dateWord(s[ui].d)} by this test` : ""}${after ? ` · right: kept unseen from ${dateWord(unseenFrom!)}, prices this test did not look at (not drawn)` : ""}${frozenOn ? ` · frozen on ${dateWord(frozenOn)}${fi === null && s.length > 1 && frozenOn.slice(0, 10) > s[n].d.slice(0, 10) ? ", after the last price in this test" : ""}` : ""}`}</Note>
      {years.length > 1 && (
        <View accessibilityLabel="Year by year">
          <YearRow a="Year" b="Rule" c="Same amount in SPY" head />
          {years.map((y) => <YearRow key={y.year} a={`${y.year}${y.part ? " (part)" : ""}`} b={pct(y.rule)} c={pct(y.spy)} />)}
        </View>
      )}
    </View>
  );
}
function YearRow({ a, b, c, head = false }: { a: string; b: string; c: string; head?: boolean }) {
  const t = useTheme(), p = { size: head ? "cap" as const : "sm" as const, tone: head ? "text2" as const : "text" as const, weight: head ? "600" as const : "400" as const };
  return <View accessible accessibilityLabel={head ? undefined : `${a}: rule ${b}, SPY ${c}`} style={{ flexDirection: "row", gap: t.space[2], paddingVertical: t.space[2], borderBottomWidth: 1, borderBottomColor: t.c.line }}><T {...p} style={{ flex: 1.2 }}>{a}</T><T {...p} style={{ flex: 1, textAlign: "right" }}>{b}</T><T {...p} style={{ flex: 1.7, textAlign: "right" }}>{c}</T></View>;
}
function Key({ colour, words, dashed = false }: { colour: string; words: string; dashed?: boolean }) {
  return <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><Svg width={16} height={4}><Path d="M0 2 H16" stroke={colour} strokeWidth={dashed ? 2 : 3} strokeDasharray={dashed ? "4 3" : undefined} /></Svg><T size="cap" tone="text2">{words}</T></View>;
}
