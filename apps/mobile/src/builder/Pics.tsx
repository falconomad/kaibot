// The builder's pictures (the web's profiles/builder/Pics.tsx; figures and sentences: pictures.ts): what a setting does, drawn
// from the setting itself over a made-up price. Each says in words what it shows.
import type { ReactNode } from "react";
import { View } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import Svg, { Circle, G, Path, Text as SvgText } from "react-native-svg";
import { CURVE, MARKET, PRICE_BOX, band, type BarRow, linePath, lossRows, type PriceStory, priceScale, profitStory, stopStory } from "@kaibot/shared/profiles/builder/pictures";
import type { Settings } from "@kaibot/shared/profiles/custom/contract";
import { useMove } from "../custom/move";
import { type Theme, useTheme } from "../theme";
import { T } from "../ui/Text";
import { face } from "../ui/platform";
import { Cap, useHue } from "./Parts";

const hidden = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;
/** The picture's own words, in its box of 640: about 13 pt on a phone. */
const PX = 26;
const words = (fill: string, bold = true) => ({ fill, fontSize: PX, fontFamily: face(bold ? "600" : "400") });
const line = { fill: "none", strokeLinejoin: "round", strokeLinecap: "round" } as const;
const ink = (t: Theme, tone: "loss" | "gain" | "warn") => (tone === "loss" ? [t.c.loss, t.c.loss] : tone === "gain" ? [t.c.gain, t.c.gain] : [t.c.warn, t.c.warnText]);

function Price({ s }: { s: PriceStory }) {
  const t = useTheme(), { w, h } = PRICE_BOX, { x, y } = priceScale(s), { prices, sold, trail } = s;
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={`Made-up prices. ${s.say}`}>
      <Svg {...hidden} width="100%" style={{ aspectRatio: w / h }} viewBox={`0 0 ${w} ${h}`}>
        <Path d={`M0 ${y(100)} H${w}`} stroke={t.c.control} strokeWidth={2} strokeDasharray="2 5" /><SvgText x={w - 8} y={y(100) + PX * 1.2} textAnchor="end" {...words(t.c.text2, false)}>bought at $100</SvgText>
        {s.lines.map((l) => { const [c, tx] = ink(t, l.tone), up = l.above || y(l.v) > h - 40, mid = l.tone === "loss"; return (
          <G key={l.text}><Path d={`M0 ${y(l.v)} H${w}`} stroke={c} strokeWidth={2} strokeDasharray="6 5" /><SvgText x={mid ? w * 0.45 : 8} y={y(l.v) + (up ? -PX * 0.45 : PX * 1.2)} textAnchor={mid ? "middle" : "start"} {...words(tx)}>{l.text}</SvgText></G>); })}
        {trail && <Path {...line} d={linePath(trail, x, y)} stroke={t.c.warn} strokeWidth={2} />}
        <Path {...line} d={linePath(sold >= 0 ? prices.slice(0, sold + 1) : prices, x, y)} stroke={t.c.seaInk} strokeWidth={3} />
        {sold >= 0 && <Path {...line} d={linePath(prices, x, y)} stroke={t.c.seaInk} strokeOpacity={0.3} strokeWidth={3} />}
        {sold >= 0 && <Circle cx={x(sold)} cy={y(prices[sold])} r={8} fill={t.c.ink} />}
      </Svg>
    </View>
  );
}
const Said = ({ children }: { children: string }) => <T size="cap" accessibilityLiveRegion="polite">{children}</T>;
function Keys({ rows }: { rows: { c: string; text: string; box?: boolean }[] }) {
  const t = useTheme();
  return <View {...hidden} style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[4], rowGap: t.space[1] }}>{rows.map((r) => <View key={r.text} style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><View style={r.box ? { width: 11, height: 11, borderRadius: 6, backgroundColor: r.c } : { width: 14, height: 3, backgroundColor: r.c }} /><T size="cap">{r.text}</T></View>)}</View>;
}
export function StopPic({ eff }: { eff: Settings }) {
  const t = useTheme(), s = stopStory(eff);
  return <><Price s={s} />{s.trail && <Keys rows={[{ c: t.c.warn, text: "trailing stop" }]} />}<Said>{s.say}</Said></>;
}
export function ProfitPic({ eff }: { eff: Settings }) {
  const s = profitStory(eff);
  return <><Price s={s} /><Said>{s.say}</Said></>;
}
export function MarketPic({ on, does }: { on: boolean; does: string }) {
  const t = useTheme(), { w, h, weak } = MARKET, hue = t.hue("XLB").h;
  return (
    <>
      <View accessible accessibilityRole="image" accessibilityLabel="Made-up line: the market falls below its average for a while"><Svg {...hidden} width="100%" style={{ aspectRatio: w / h }} viewBox={`0 0 ${w} ${h}`}>
        {on && <><Path {...line} d={`M${weak.from} ${weak.y} H${weak.to}`} stroke={t.c.warn} strokeWidth={6} /><SvgText x={(weak.from + weak.to) / 2} y={h - 1} textAnchor="middle" {...words(t.c.warnText)} fontSize={20}>weak</SvgText></>}
        <Path {...line} d={MARKET.avg} stroke={t.c.text2} strokeWidth={2} strokeDasharray="6 5" /><Path {...line} d={MARKET.spy} stroke={hue} strokeWidth={3} />
      </Svg></View>
      <Keys rows={[{ c: hue, text: "S&P 500 fund" }, { c: t.c.text2, text: "its average" }]} /><Said>{does}</Said>
    </>
  );
}
export function CurvePic() {
  const t = useTheme(), { w, h } = CURVE;
  return (
    <>
      <View accessible accessibilityRole="image" accessibilityLabel="Made-up example of a test: the rule beside the S&P 500 fund"><Svg {...hidden} width="100%" style={{ aspectRatio: w / h }} viewBox={`0 0 ${w} ${h}`}><Path {...line} d={CURVE.spy} stroke={t.c.text2} strokeWidth={2} /><Path {...line} d={CURVE.rule} stroke={t.c.seaInk} strokeWidth={3} /></Svg></View>
      <Keys rows={[{ c: t.c.seaInk, text: "your rule" }, { c: t.c.text2, text: "S&P 500 fund" }]} />
    </>
  );
}

/** A bar that grows from the left to `share` (0 to 1) of its box. */
function Grow({ share, colour, round = false }: { share: number; colour: string; round?: boolean }) {
  const x = useMove(Math.min(1, Math.max(0, share))), grow = useAnimatedStyle(() => ({ transform: [{ scaleX: x.get() }] }));
  return <Animated.View style={[{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: colour, transformOrigin: "left", borderRadius: round ? 7 : 0 }, grow]} />;
}
/** Every stock from best to worst: where it buys, where it still keeps. */
export function Band({ eff, of }: { eff: Settings; of: number }) {
  const t = useTheme(), v = band(eff, of);
  return (
    <>
      <View {...hidden} style={{ height: 44, borderRadius: t.radius.input, backgroundColor: t.c.line, overflow: "hidden" }}><Grow share={v.exit} colour={t.c.pGuidedLine} /><Grow share={v.enter} colour={t.c.pGuided} /></View>
      <Keys rows={[{ c: t.c.pGuided, text: "buys from here", box: true }, { c: t.c.pGuidedLine, text: "still keeps here", box: true }]} /><Cap live>{v.say}</Cap>
    </>
  );
}
/** Name, bar and value in one row each. */
export function Bars({ rows, foot }: { rows: BarRow[]; foot?: ReactNode }) {
  const t = useTheme(), hue = useHue(), of: Record<string, string> = { a: t.c.sea, b: t.hue("XLV").h, c: t.c.ai, d: t.hue("XLF").h };
  return (
    <>
      <View style={{ gap: t.space[2] }}>{rows.map((r) => (
        <View key={r.name} accessible accessibilityLabel={`${r.name}: ${r.value}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 24 }}>
          <T size="sm" style={{ width: 128 }}>{r.name}</T><View {...hidden} style={{ flex: 1, height: 14, borderRadius: 7, backgroundColor: t.c.line, overflow: "hidden" }}><Grow round share={r.share / 100} colour={of[r.tone] ?? hue} /></View><T size="sm" weight="600" style={{ minWidth: 40, textAlign: "right" }}>{r.value}</T>
        </View>))}</View>
      {foot}
    </>
  );
}
export function PotRows({ eff }: { eff: Settings }) {
  const t = useTheme(), c = { gain: t.c.gain, warn: t.c.warn, loss: t.c.loss };
  return <View>{lossRows(eff).map((r, i) => <View key={r.name} accessible style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.tap, borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}><View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c[r.tone] }} /><T size="sm" style={{ flex: 1 }}>{r.name}</T><T size="sm" weight="600">{r.value}</T></View>)}</View>;
}
