// The minimal light behind every page (app.css body::before): one soft ellipse in the glow's colour that runs out into
// the page's own, at the place's anchor (lib/glow.ts). Moving between tabs lets it drift from the last place in 600 ms.
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { StyleSheet, View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";
import { ANCHORS, type Anchor } from "@kaibot/shared/glow";
import { useTheme } from "../theme";
import { timing, useStill } from "./motion";

/** Whether this page is the one on screen: tab pages stay alive behind each other. */
function useFocused() {
  const [on, set] = useState(false);
  useFocusEffect(useCallback(() => { set(true); return () => set(false); }, []));
  return on;
}
const FINE = 8;
let last: Anchor | null = null;
export function PageGlow({ anchor }: { anchor: Anchor }) {
  const t = useTheme(), still = useStill(), { width: w, height: h } = useWindowDimensions(), focused = useFocused();
  const from = ANCHORS[last ?? anchor], to = ANCHORS[anchor];
  const x = useSharedValue((from[0] * w) / 100), y = useSharedValue((from[1] * h) / 100);
  useEffect(() => {
    if (!focused) return;
    const px = (to[0] * w) / 100, py = (to[1] * h) / 100;
    if (still || last === null || last === anchor) { x.set(px); y.set(py); }
    else {
      const f = ANCHORS[last];
      x.set((f[0] * w) / 100); y.set((f[1] * h) / 100);
      x.set(withTiming(px, timing("glow"))); y.set(withTiming(py, timing("glow")));
    }
    last = anchor;
  }, [focused, anchor, w, h, still, to, x, y]);
  const move = useAnimatedStyle(() => ({ transform: [{ translateX: x.get() }, { translateY: y.get() }] }));
  // the ellipse: 110% of the screen's width and 70% of its height to each side of its centre
  const rx = w * 1.1, ry = h * 0.7;
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { backgroundColor: t.c.bg, overflow: "hidden" }]}>
      <Animated.View style={[{ position: "absolute", left: w / 2 - rx, top: h / 2 - ry }, move]}>
        {/* drawn small and stretched: a soft light needs no more, and a phone would paint nine million points for each page */}
        <View style={{ width: (rx * 2) / FINE, height: (ry * 2) / FINE, transformOrigin: "left top", transform: [{ scale: FINE }] }}>
        <Svg width={(rx * 2) / FINE} height={(ry * 2) / FINE}>
          <Defs><RadialGradient id="glow" cx="50%" cy="50%" rx="50%" ry="50%"><Stop offset="0" stopColor={t.glow} /><Stop offset="0.6" stopColor={t.c.bg} /></RadialGradient></Defs>
          <Rect width={(rx * 2) / FINE} height={(ry * 2) / FINE} fill="url(#glow)" />
        </Svg>
        </View>
      </Animated.View>
    </View>
  );
}
