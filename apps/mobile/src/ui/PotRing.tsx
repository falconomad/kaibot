// The pot as a ring (the web's components/PotRing.tsx; owner, 22 Dec 2026): a thick piece with round corners per
// sector in the ring's own colour, then cash. It draws itself while the middle counts up. A tap on a slice or its chip shows only
// that sector; a finger held on the ring, or drawn sideways over it, goes from slice to slice, and a vertical swipe still
// scrolls the page. The geometry, the words and the frames are lib/ring.ts.
import { useMemo } from "react";
import { ScrollView, View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { FadeIn, FadeInDown, ZoomIn } from "react-native-reanimated";
import Svg, { Defs, G, Path, RadialGradient, Stop } from "react-native-svg";
import { HUE_ICONS } from "@kaibot/shared/hueIcons";
import { RING, RING_COLOURS, type RingStock, ringCentre, ringSentence, ringSlices, shareText, sliceAt, sliceShape, useRing } from "@kaibot/shared/ring";
import { useTheme } from "../theme";
import { CompanyTile } from "./CompanyTile";
import { Icon } from "./Icon";
import { Chip } from "./Pill";
import { T } from "./Text";
import { useStill } from "./motion";
import { buzz } from "./platform";
import { SECTOR_ICON_PATH } from "./sectorIcons";

const icon = (k: string) => (k === "cash" ? HUE_ICONS.wallet : SECTOR_ICON_PATH[k] ?? SECTOR_ICON_PATH.other);
/** `share` of one #RRGGBB colour in another (the web's color-mix). */
const mix = (a: string, b: string, share: number) => `#${[1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * share + parseInt(b.slice(i, i + 2), 16) * (1 - share)).toString(16).padStart(2, "0")).join("")}`;

export function PotRing({ stocks, cash, pot, limit = null, note = null, only, onOnly }: { stocks: RingStock[]; cash: number | null; pot: number; /** the level's sector limit, in percent */ limit?: number | null; /** the limits in words, under the chips */ note?: { text: string; near: boolean } | null; only: string | null; onOnly: (sector: string | null) => void }) {
  const t = useTheme(), still = useStill(), figures = JSON.stringify([stocks, cash, pot]);
  // the same figures are the same ring: a redraw of the page starts no motion
  const slices = useMemo(() => { const [s, c, p] = JSON.parse(figures) as [RingStock[], number | null, number]; return ringSlices(s, c, p); }, [figures]);
  const f = useRing(slices, only, still);
  if (!slices.length) return null;
  const picked = slices.find((s) => s.key === only) ?? null, c = ringCentre(slices, only, pot, limit);
  // the colour itself, and what the chip makes of it (the web's potring.css .ring-hue)
  const dark = t.scheme === "dark", colour = (k: string) => RING_COLOURS[k][dark ? 0 : 1], ink = (k: string) => (dark ? mix(colour(k), "#FFFFFF", 0.68) : mix(colour(k), "#000000", 0.8));
  const chip = (k: string) => ({ h: colour(k), ht: mix(colour(k), t.c.bg, dark ? 0.2 : 0.12), hl: mix(colour(k), t.c.bg, dark ? 0.46 : 0.4) });
  const pick = (k: string | null) => { if (k !== only) buzz("toggle"); onOnly(k === only ? null : k); };
  const over = (x: number, y: number) => { const k = sliceAt(slices, x, y, true); if (k && k !== "centre" && k !== only) { buzz("tick"); onOnly(k); } };
  const follow = (g: ReturnType<typeof Gesture.Pan>) => g.runOnJS(true).onStart((e) => over(e.x, e.y)).onUpdate((e) => over(e.x, e.y));
  const tap = Gesture.Tap().withTestId("ring-tap").runOnJS(true).maxDistance(10).onEnd((e) => { const k = sliceAt(slices, e.x, e.y); if (k === "centre") { if (only !== null) pick(null); } else if (k) pick(k); });
  const gesture = Gesture.Race(follow(Gesture.Pan().activeOffsetX([-8, 8]).failOffsetY([-12, 12])), follow(Gesture.Pan().withTestId("ring-drag").activateAfterLongPress(160)), tap);
  const inn = still ? FadeIn.duration(t.duration.fast) : FadeInDown.duration(t.duration.slow);
  return (
    <View testID="ring" style={{ alignItems: "center", gap: t.space[3] }}>
      <GestureDetector gesture={gesture}>
        <View accessible accessibilityRole="image" accessibilityLabel={ringSentence(slices, pot)} testID="ring-picture" style={{ width: RING.size, height: RING.size }}>
          <Svg width={RING.size} height={RING.size} viewBox={`0 0 ${RING.size} ${RING.size}`}>
            <Defs>{slices.map(({ key: k }) => { const n = k === "cash" ? 1 : 0; return (
              <RadialGradient key={k} id={`ring-${k}`} gradientUnits="userSpaceOnUse" cx={RING.c} cy={RING.c} fx={RING.c} fy={RING.c} r={RING.outer}>
                <Stop offset={RING.inner / RING.outer} stopColor={mix(colour(k), "#000000", 1 - RING.shade[n])} /><Stop offset={1} stopColor={mix(colour(k), "#FFFFFF", 1 - RING.light[n])} /></RadialGradient>); })}</Defs>
            {f.slices.map((s) => { const g = sliceShape(s, f, slices.length === 1); return g.d ? <G key={s.key} x={g.x} y={g.y}><Path d={g.d} fill={`url(#ring-${s.key})`} fillOpacity={picked && picked.key !== s.key ? 0.3 : 1} /></G> : null; })}
          </Svg>
          <View pointerEvents="none" style={{ position: "absolute", left: 48, right: 48, top: 48, bottom: 48 }}>
            <Animated.View key={c.key} entering={inn} style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
              {picked && <Icon d={icon(picked.key)} size={24} color={ink(picked.key)} />}
              <T size="cap" tone="text2" maxFontSizeMultiplier={1.1} style={{ textAlign: "center", maxWidth: 110 }}>{c.title}</T>
              <T size="xl" maxFontSizeMultiplier={1.1} testID="ring-share" style={{ fontSize: t.type.xl * 1.5, lineHeight: Math.round(t.type.xl * 1.65), letterSpacing: -1.4 }}>{f.open < 1 ? `${Math.round(c.pct * f.open)}%` : shareText(c.pct)}</T>
              <T size="cap" tone="text2" maxFontSizeMultiplier={1.1}>{c.amount}</T>
              {c.limit && <T size="cap" weight={c.near ? "600" : "400"} tone={c.near ? "amber" : "text2"} maxFontSizeMultiplier={1.1}>{c.limit}</T>}
            </Animated.View>
          </View>
        </View>
      </GestureDetector>
      {picked && picked.stocks.length > 0 && (
        <View key={picked.key} testID="ring-tiles" accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "center", gap: t.space[2] }}>
          {picked.stocks.map((s, i) => <Animated.View key={s} entering={still ? undefined : ZoomIn.delay(Math.min(i, 12) * 48).duration(t.duration.slow)}><CompanyTile symbol={s} size={40} /></Animated.View>)}
        </View>)}
      {/* one row, to the screen's edge */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel="Show one sector" style={{ alignSelf: "stretch", marginHorizontal: -t.space[4], flexGrow: 0 }} contentContainerStyle={{ gap: t.space[2], paddingHorizontal: t.space[4], flexGrow: 1 }}>
        {[...slices].sort((a, b) => Number(a.key === "cash") - Number(b.key === "cash") || b.value - a.value).map((s) => (
          <Chip small key={s.key} label={`${s.name} ${shareText(s.pct)}`} on={only === s.key} colors={chip(s.key)} onPress={() => pick(s.key)} icon={<Icon d={icon(s.key)} size={16} color={ink(s.key)} />} />))}
      </ScrollView>
      {note && <T size="cap" tone="text2" weight={note.near ? "600" : "400"} style={[{ textAlign: "center" }, note.near && { color: t.c.warnText }]}>{note.text}</T>}
    </View>
  );
}
