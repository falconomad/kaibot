// The pictures over the Custom wizard's controls (the web's profiles/custom/Pictures.tsx, Bubbles.tsx, NetPin.tsx; geometry
// and sentences: pics.ts, netpin.ts). Each is decoration; its sentence says the same and is read when it changes.
import { LinearGradient } from "expo-linear-gradient";
import type { ReactNode } from "react";
import { View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import Svg, { Circle, Path } from "react-native-svg";
import type { Capabilities, Settings } from "@kaibot/shared/profiles/custom/contract";
import { ICON, SECTOR_ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import { netPin } from "@kaibot/shared/profiles/custom/netpin";
import { BUBBLES, BUBBLE_BOX, FALL_BOX, FALL_PATH, NET_PIC, SAMPLE_STOCKS, TREND, fallView, fallY, netsView, potBarView, rankView } from "@kaibot/shared/profiles/custom/pics";
import { sectorCount, sectorName, stocksWord } from "@kaibot/shared/profiles/custom/universe";
import { useTheme } from "../theme";
import { CompanyTile } from "../ui/CompanyTile";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { useMove } from "./move";

const hidden = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;
const fill = { position: "absolute", left: 0, right: 0, top: 0, bottom: 0 } as const;
const Say = ({ children, warn = false }: { children: ReactNode; warn?: boolean }) => <T size="sm" tone={warn ? "amber" : "text"} accessibilityLiveRegion="polite">{children}</T>;
function Head({ children, sample = false }: { children: string; sample?: boolean }) {
  const t = useTheme();
  return <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: t.space[2] }}><T weight="600" style={{ flex: 1 }}>{children}</T>
    {sample && <View style={{ borderWidth: 1, borderStyle: "dashed", borderColor: t.c.control, borderRadius: t.radius.tag, paddingHorizontal: t.space[2], paddingVertical: 2 }}><T size="cap" weight="600" tone="text2">Sample</T></View>}</View>;
}
/** A bar that grows from one end to `share` (0-1) of its box. */
function Grow({ share, colour, from = "left", style }: { share: number; colour: string; from?: "left" | "right"; style?: object }) {
  const x = useMove(share), grow = useAnimatedStyle(() => ({ transform: [{ scaleX: x.get() }] }));
  return <Animated.View style={[fill, { backgroundColor: colour, transformOrigin: from }, style, grow]} />;
}
export function RankBand({ eff, n }: { eff: Settings; n: number }) {
  const t = useTheme(), v = rankView(eff, n), key = (c: string, words: string) => <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1] }}><View style={{ width: 11, height: 11, borderRadius: 3, backgroundColor: c }} /><T size="cap">{words}</T></View>;
  return (
    <View style={{ gap: t.space[2], paddingTop: t.space[3] }}>
      <Head>Every stock, best to worst</Head>
      <View {...hidden} style={{ height: 44, borderRadius: t.radius.input, backgroundColor: t.c.line, overflow: "hidden" }}><Grow share={v.exit / 100} colour={t.c.pGuidedLine} /><Grow share={v.enter / 100} colour={t.c.pGuided} /></View>
      <View {...hidden} style={{ flexDirection: "row", gap: t.space[4] }}>{key(t.c.pGuided, "buys from here")}{key(t.c.pGuidedLine, "still keeps here")}</View>
      <Say>{v.say}</Say>
    </View>
  );
}
function Dot({ on, colour }: { on: boolean; colour: string }) {
  const t = useTheme(), x = useMove(on ? 1 : 0.45), s = useAnimatedStyle(() => ({ transform: [{ scale: x.get() }] }));
  return <Animated.View style={[{ width: 10, height: 10, borderRadius: 3, backgroundColor: on ? colour : t.c.lineStrong }, s]} />;
}
export function NameDots({ names }: { names: number }) {
  const t = useTheme(), hue = [t.c.sea, t.c.ai, t.c.pGuided, t.hue("XLV").h, t.hue("XLI").h], row = (from: number) => <View style={{ flexDirection: "row", justifyContent: "space-between" }}>{Array.from({ length: 25 }, (_, i) => from + i).map((i) => <Dot key={i} on={i < names} colour={hue[i % 5]} />)}</View>;
  return <View {...hidden} style={{ gap: t.space[1] }}>{row(0)}{row(25)}</View>;
}
export function FallPic({ end }: { end: number | null }) {
  const t = useTheme(), v = fallView(end), { w, h } = FALL_BOX, at = useMove(v.at), veil = useMove(v.hit ? 0.82 : 0, "base"), y = useMove(end == null ? 0 : Math.min(fallY(end), h - 4)), seen = useMove(end == null ? 0 : 1, "base");
  const cover = useAnimatedStyle(() => ({ left: `${at.get() * 100}%`, opacity: veil.get() })), line = useAnimatedStyle(() => ({ transform: [{ translateY: y.get() }], opacity: seen.get() }));
  return (
    <View style={{ gap: t.space[2], paddingTop: t.space[3] }}>
      <Head sample>The run end, in a made-up fall</Head>
      <View {...hidden} style={{ height: h, borderRadius: t.radius.input, overflow: "hidden", backgroundColor: t.hue("XLV").ht }}>
        <Svg width="100%" height={h} viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none"><Path d={`M0 16 H${w}`} stroke={t.c.control} strokeDasharray="3 5" fill="none" /><Path d={FALL_PATH} stroke={t.c.seaInk} strokeWidth={3} strokeLinejoin="round" fill="none" /></Svg>
        <Animated.View style={[{ position: "absolute", top: 0, bottom: 0, width: "100%", backgroundColor: t.c.surface }, cover]} />
        <Animated.View style={[{ position: "absolute", left: 0, right: 0, top: 0 }, line]}><Svg width="100%" height={2}><Path d="M0 1 H1000" stroke={t.c.loss} strokeWidth={2} strokeDasharray="6 5" /></Svg><T size="cap" weight="600" style={{ marginLeft: t.space[2] }}>{`run end −${end ?? 0}%`}</T></Animated.View>
      </View>
      <Say warn={v.warn}>{v.say}</Say>
    </View>
  );
}
export function TrendPic({ on }: { on: boolean }) {
  const t = useTheme();
  return (
    <View {...hidden} style={{ paddingTop: t.space[2] }}><Svg width="100%" style={{ aspectRatio: 326 / 70 }} viewBox="0 0 326 70">
      <Path d={TREND.avg} stroke={t.c.slate} strokeWidth={2} strokeDasharray="5 4" fill="none" /><Path d={TREND.up} stroke={t.c.pGuided} strokeWidth={3} strokeLinejoin="round" fill="none" />
      {on ? <Circle cx={TREND.dot.x} cy={TREND.dot.y} r={TREND.dot.r} fill={t.c.ink} /> : <Path d={TREND.down} stroke={t.c.warn} strokeWidth={3} strokeLinejoin="round" fill="none" />}
    </Svg></View>
  );
}
export function PotAtMost({ eff, last }: { eff: Settings; last: string | null }) {
  const t = useTheme(), v = potBarView(eff), hue = { inv: t.c.sea, sect: t.hue("XLV").h, one: t.c.ai, cash: t.hue("XLF").h }, share = (c: string) => v.rows.find((r) => r.c === c)!.pct / 100;
  return (
    <View style={{ gap: t.space[2] }}>
      <Head>Your pot, at most</Head>
      <View {...hidden} style={{ height: 56, borderRadius: t.radius.row, overflow: "hidden", backgroundColor: t.c.line }}>
        <Grow share={share("inv")} colour={hue.inv} /><Grow share={share("sect")} colour={hue.sect} style={{ top: 22 }} /><Grow share={share("one")} colour={hue.one} style={{ top: 39 }} /><Grow share={share("cash")} colour={hue.cash} from="right" />
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[1] }}>{v.rows.map((r) => (
        <View key={r.key} accessible style={{ flexGrow: 1, paddingVertical: 2, paddingHorizontal: 2, borderRadius: t.radius.input, borderWidth: 2, borderColor: last === r.key ? t.c.lineStrong : "transparent" }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1] }}><View style={{ width: 9, height: 9, borderRadius: 3, backgroundColor: hue[r.c] }} /><T size="cap" style={{ flexShrink: 1 }} maxFontSizeMultiplier={1.15}>{r.name}</T></View><T weight="600">{`${r.pct}%`}</T></View>))}</View>
      {v.say && <Say>{v.say}</Say>}
    </View>
  );
}
function BigNet({ icon, off }: { icon: string; off: boolean }) {
  const t = useTheme(), x = useMove(off ? 1 : 0), drop = useAnimatedStyle(() => ({ opacity: 1 - x.get(), transform: [{ translateY: x.get() * 64 }, { rotate: `${x.get() * 28}deg` }] })), ghost = useAnimatedStyle(() => ({ opacity: x.get() }));
  return (
    <View style={{ width: 64, height: 80 }}>
      <Animated.View style={[fill, ghost]}><Svg width={64} height={64} viewBox="0 0 24 24"><Path d={ICON.safety} fill="none" stroke={t.c.control} strokeWidth={1.2} strokeDasharray="2 2" /></Svg></Animated.View>
      <Animated.View style={[{ width: 64, height: 64, alignItems: "center", justifyContent: "center" }, drop]}><View style={fill}><Svg width={64} height={64} viewBox="0 0 24 24"><Path d={ICON.safety} fill={t.c.gainTint} stroke={t.c.gain} strokeWidth={1.4} /></Svg></View><View><Icon d={icon} size={22} color={t.c.gain} /></View></Animated.View>
    </View>
  );
}
export function NetsPic({ eff }: { eff: Settings }) {
  const t = useTheme(), v = netsView(eff);
  return (
    <View style={{ gap: t.space[2] }}>
      <View {...hidden} style={{ height: 156, borderRadius: t.radius.row, overflow: "hidden" }}><LinearGradient colors={[t.c.seaTint, t.c.bg]} style={{ flex: 1, paddingTop: t.space[3], gap: t.space[2] }}>
        <View style={{ flexDirection: "row", justifyContent: "center", gap: t.space[3] }}>{SAMPLE_STOCKS.map((s) => <CompanyTile key={s} symbol={s} size={44} />)}</View>
        <View style={{ flexDirection: "row", justifyContent: "space-around" }}>{NET_PIC.map(([k, icon]) => <BigNet key={k} icon={icon} off={v.off(k)} />)}</View></LinearGradient>
      </View>
      <Say warn={v.gap}><T size="sm" weight="600" tone={v.gap ? "amber" : "text"}>{v.say[0]}</T>{v.say[1]}</Say>
    </View>
  );
}
/** The sectors as circles sized by their count; all eleven is the whole S&P 500. */
export function SectorBubbles({ picked, exclude, onTap, disabled = false }: { picked: string[]; exclude: string[]; onTap: (code: string) => void; disabled?: boolean }) {
  const { w, h } = BUBBLE_BOX, room = Math.min(420, useWindowDimensions().width - 32), small = Math.min(1, room / 361), pct = (n: number, of: number) => `${(n / of) * 100}%` as const;
  return (
    <View accessibilityLabel="Sectors" style={{ width: "100%", maxWidth: 420, alignSelf: "center", aspectRatio: w / h }}>
      {BUBBLES.map((b) => <View key={b.k} style={{ position: "absolute", left: pct(b.x, w), top: pct(b.y, h), width: pct(b.d, w), aspectRatio: 1 }}><Bubble b={b} on={picked.includes(b.k)} n={sectorCount(b.k, exclude)} disabled={disabled} small={small} tap={() => onTap(b.k)} /></View>)}
    </View>
  );
}
function Bubble({ b, on, n, disabled, small, tap }: { b: (typeof BUBBLES)[number]; on: boolean; n: number; disabled: boolean; /** the words shrink with the circles on a narrow phone; the full name is spoken */ small: number; tap: () => void }) {
  const t = useTheme(), k = t.hue(b.k), x = useMove(on ? 1.02 : 0), grow = useAnimatedStyle(() => ({ transform: [{ scale: x.get() }] })), ink = on ? t.c.bg : k.h;
  return (
    <Press onPress={() => { buzz("tick"); tap(); }} disabled={disabled} scale={0.94} accessibilityRole="checkbox" accessibilityLabel={`${sectorName(b.k)}, ${stocksWord(n)}`} accessibilityState={{ checked: on, disabled }} style={{ width: "100%", height: "100%", borderRadius: 999, borderWidth: 2, borderColor: k.h, overflow: "hidden", alignItems: "center", justifyContent: "center" }}>
      <Animated.View style={[fill, { backgroundColor: k.h, borderRadius: 999 }, grow]} />
      <View><Icon d={SECTOR_ICON[b.k]} size={Math.round(17 * small)} color={ink} /></View><T size="cap" weight="600" maxFontSizeMultiplier={1} numberOfLines={b.l.includes(" ") && b.d < 84 ? 2 : 1} adjustsFontSizeToFit minimumFontScale={0.7} style={{ color: ink, fontSize: 12.6 * small, lineHeight: 14 * small, textAlign: "center", paddingHorizontal: 2 }}>{b.l}</T><T size="cap" weight="600" maxFontSizeMultiplier={1} style={{ color: ink, fontSize: 12.6 * small, lineHeight: 14 * small }}>{n}</T>
    </Press>
  );
}
function PinShield({ on }: { on: boolean }) {
  const t = useTheme(), x = useMove(on ? 0 : 1), drop = useAnimatedStyle(() => ({ transform: [{ translateY: x.get() * 7 }, { rotate: `${x.get() * 16}deg` }] }));
  return <Animated.View style={drop}><Icon d={on ? ICON.safety : ICON.shieldoff} size={17} color={on ? t.c.gain : t.c.warn} /></Animated.View>;
}
export function NetPin({ caps, eff }: { caps: Capabilities; eff: Settings }) {
  const t = useTheme(), v = netPin(caps, eff);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: t.space[2], minHeight: 28 }}>
      <View {...hidden} style={{ flexDirection: "row", gap: 2 }}>{v.shields.map((s) => <PinShield key={s.k} on={s.on} />)}</View>
      <T size="cap" weight="600" accessibilityLiveRegion="polite" style={{ color: v.warn ? t.c.warnText : t.c.gain }}>{v.say}</T>
    </View>
  );
}
