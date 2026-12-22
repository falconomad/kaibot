// The pot as a ring (the web's components/PotRing.tsx; owner, 22 Dec 2026): a slice per sector in its hue, then cash;
// hairlines show the single stocks. It draws itself while the middle counts up. A tap on a slice or its chip shows only
// that sector; a finger held on the ring, or drawn sideways over it, goes from slice to slice, and a vertical swipe still
// scrolls the page. The geometry, the words and the frames are lib/ring.ts.
import { useMemo } from "react";
import { View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { FadeIn, FadeInDown, ZoomIn } from "react-native-reanimated";
import Svg, { G, Path } from "react-native-svg";
import { RING, type RingStock, ringCentre, ringSentence, ringSlices, shareText, sliceAt, sliceShape, useRing } from "@kaibot/shared/ring";
import { useTheme } from "../theme";
import { CompanyTile } from "./CompanyTile";
import { Icon } from "./Icon";
import { Chip } from "./Pill";
import { T } from "./Text";
import { useStill } from "./motion";
import { buzz } from "./platform";
import { SECTOR_ICON_PATH } from "./sectorIcons";

const icon = (k: string) => (k === "cash" ? SECTOR_ICON_PATH.XLF : SECTOR_ICON_PATH[k] ?? SECTOR_ICON_PATH.other);

export function PotRing({ stocks, cash, pot, only, onOnly }: { stocks: RingStock[]; cash: number | null; pot: number; only: string | null; onOnly: (sector: string | null) => void }) {
  const t = useTheme(), still = useStill(), figures = JSON.stringify([stocks, cash, pot]);
  // the same figures are the same ring: a redraw of the page starts no motion
  const slices = useMemo(() => { const [s, c, p] = JSON.parse(figures) as [RingStock[], number | null, number]; return ringSlices(s, c, p); }, [figures]);
  const f = useRing(slices, only, still);
  if (!slices.length) return null;
  const picked = slices.find((s) => s.key === only) ?? null, c = ringCentre(slices, only, pot);
  const grey = { h: t.c.lineStrong, ht: t.c.surface2, hl: t.c.lineStrong }, hue = (k: string) => (k === "cash" ? grey : t.hue(k));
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
            {f.slices.map((s) => { const g = sliceShape(s, f, slices.length === 1); return g.d ? (
              <G key={s.key} x={g.x} y={g.y} opacity={picked && picked.key !== s.key ? 0.28 : 1}>
                <Path d={g.d} fill={hue(s.key).h} />{g.cuts ? <Path d={g.cuts} stroke={t.c.bg} strokeWidth={1} fill="none" /> : null}</G>) : null; })}
          </Svg>
          <View pointerEvents="none" style={{ position: "absolute", left: 44, right: 44, top: 44, bottom: 44 }}>
            <Animated.View key={c.key} entering={inn} style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
              {picked && <Icon d={icon(picked.key)} size={20} color={picked.key === "cash" ? t.c.text2 : hue(picked.key).h} />}
              <T size="cap" tone="text2" maxFontSizeMultiplier={1.1} style={{ textAlign: "center" }}>{c.title}</T>
              <T size="xl" maxFontSizeMultiplier={1.1} testID="ring-share">{f.open < 1 ? `${Math.round(c.pct * f.open)}%` : shareText(c.pct)}</T>
              <T size="cap" tone="text2" maxFontSizeMultiplier={1.1}>{c.amount}</T>
            </Animated.View>
          </View>
        </View>
      </GestureDetector>
      {picked && picked.stocks.length > 0 && (
        <View key={picked.key} testID="ring-tiles" accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "center", gap: t.space[2] }}>
          {picked.stocks.map((s, i) => <Animated.View key={s} entering={still ? undefined : ZoomIn.delay(Math.min(i, 12) * 48).duration(t.duration.slow)}><CompanyTile symbol={s} size={40} /></Animated.View>)}
        </View>)}
      <View accessibilityLabel="Show one sector" style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "center", gap: t.space[2] }}>
        {[...slices].sort((a, b) => Number(a.key === "cash") - Number(b.key === "cash") || b.value - a.value).map((s) => (
          <Chip small key={s.key} label={`${s.name} ${shareText(s.pct)}`} on={only === s.key} colors={s.key === "cash" ? { ...grey, h: t.c.text2 } : hue(s.key)} onPress={() => pick(s.key)} icon={<Icon d={icon(s.key)} size={16} color={s.key === "cash" ? t.c.text2 : hue(s.key).h} />} />))}
      </View>
    </View>
  );
}
