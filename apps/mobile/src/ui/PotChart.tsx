// The pot chart, natively (charts_v1 section 2, the web's components/PotChart.tsx): the pot, solid, against the same
// amount in SPY (dotted; SPY fully invested when the series has no invested share), in three views ($, %, Below
// peak), one y-axis each. Drawn with react-native-svg (decision 29: the web's chart is hand-drawn SVG too, so the same
// paths come out of the same maths, packages/shared/src/chart.ts; react-native-svg runs in Expo Go, no extra native
// code). The figures are read out as one sentence for VoiceOver and TalkBack; a table view comes with the
// accessibility issue.
import { useState } from "react";
import { View } from "react-native";
import Svg, { Defs, Line, LinearGradient, Path, Stop, Text as SvgText, Circle } from "react-native-svg";
import { type ChartView, VIEWS, belowText, chartGeometry, pctText } from "@kaibot/shared/chart";
import { money } from "@kaibot/shared/fmt";
import type { Curve } from "@kaibot/shared/model";
import { useTheme } from "../theme";
import { Segmented } from "./Segmented";
import { T } from "./Text";

const H = 200, PAD = { t: 10, r: 8, b: 10, l: 52 };

export function PotChart({ data, start, below, endLine, same, caption }: { data: Curve[]; start: number; below: number[];
  endLine: number | null; same: boolean; caption?: string | null }) {
  const t = useTheme();
  const [w, setW] = useState(0);
  const [view, setView] = useState<ChartView>("usd");
  if (data.length < 2)
    return (
      <View accessibilityLabel="Pot chart: no history yet" style={{ padding: t.space[4], gap: t.space[1] }}>
        <T weight="600">No history yet</T>
        <T size="sm" tone="text2">The line starts at the first close and runs next to the S&amp;P 500 from the same start.</T>
      </View>
    );
  const g = w > 0 ? chartGeometry({ data, start, view, peaks: below, endLine, same, width: w, height: H, pad: PAD }) : null;
  const last = data.at(-1)!;
  const spyLast = same && last.spyMatched !== undefined ? last.spyMatched : last.spy;
  const spyName = same ? "The same amount in SPY" : "S&P 500 (SPY)";
  const summary = view === "peak" ? `Pot chart, below peak view: ${belowText(below.at(-1) ?? 0)}.`
    : view === "pct" ? `Pot chart, percent view: pot ${pctText((last.pot / start - 1) * 100)}, ${spyName} ${pctText((spyLast / start - 1) * 100)} since the start.`
    : `Pot chart: pot ${money(last.pot)}, ${spyName} ${money(spyLast)}, from ${money(start)} at the start, over ${data.length} sessions.`;
  return (
    <View style={{ gap: t.space[3] }}>
      <Segmented label="Chart view" items={VIEWS} value={view} onChange={setView} />
      <View accessible accessibilityRole="image" accessibilityLabel={summary} onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ height: H }}>
        {g && (
          <Svg width={w} height={H}>
            <Defs>
              <LinearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
                <Stop offset="0" stopColor={t.c.sPot} stopOpacity={0.22} />
                <Stop offset="1" stopColor={t.c.sPot} stopOpacity={0} />
              </LinearGradient>
            </Defs>
            {g.ticks.map((k) => (
              <Line key={k.v} x1={PAD.l} x2={w - PAD.r} y1={k.y} y2={k.y} stroke={t.c.sGrid} strokeWidth={1} />
            ))}
            {g.ticks.map((k) => (
              <SvgText key={`l${k.v}`} x={PAD.l - 6} y={k.y + 4} fontSize={t.type.cap - 2} fill={t.c.text3} textAnchor="end">{k.label}</SvgText>
            ))}
            <Line x1={PAD.l} x2={w - PAD.r} y1={g.zeroY} y2={g.zeroY} stroke={t.c.lineStrong} strokeWidth={1} />
            {g.endY !== null && <Line x1={PAD.l} x2={w - PAD.r} y1={g.endY} y2={g.endY} stroke={t.c.loss} strokeWidth={1} strokeDasharray="4 4" />}
            <Path d={g.area} fill="url(#fill)" />
            {g.spy ? <Path d={g.spy} stroke={t.c.sSpy} strokeWidth={2} strokeDasharray="2 4" strokeLinecap="round" fill="none" /> : null}
            <Path d={g.pot} stroke={view === "peak" ? t.c.loss : t.c.sPot} strokeWidth={2} fill="none" strokeLinejoin="round" />
            {g.last && <Circle cx={g.last.x} cy={g.last.y} r={4} fill={view === "peak" ? t.c.loss : t.c.sPot} />}
          </Svg>
        )}
      </View>
      {view !== "peak" ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[4] }}>
          <T size="sm"><T size="sm" style={{ color: t.c.sPot }}>━ </T>Pot {view === "usd" ? money(last.pot) : pctText((last.pot / start - 1) * 100)}</T>
          <T size="sm" tone="text2"><T size="sm" style={{ color: t.c.sSpy }}>┅ </T>{spyName} {view === "usd" ? money(spyLast) : pctText((spyLast / start - 1) * 100)}</T>
        </View>
      ) : (
        <T size="sm" tone="text2">{belowText(below.at(-1) ?? 0)}{endLine ? ` · the rule ends at ${endLine}% below its peak` : ""}</T>
      )}
      {caption ? <T size="cap" tone="text3">{caption}</T> : null}
    </View>
  );
}
