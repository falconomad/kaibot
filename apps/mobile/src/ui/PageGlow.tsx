// The minimal light behind every page (app.css body::before): one soft ellipse in the glow's colour that runs out into
// the page's own, at the place's anchor (lib/glow.ts). Moving between tabs lets it drift from the last place in 600 ms.
import { useIsFocused } from "expo-router/react-navigation";
import { useEffect } from "react";
import { StyleSheet, View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";
import { ANCHORS, type Anchor } from "@kaibot/shared/glow";
import { useTheme } from "../theme";
import { timing, useStill } from "./motion";

let last: Anchor | null = null;
export function PageGlow({ anchor }: { anchor: Anchor }) {
  const t = useTheme(), still = useStill(), { width: w, height: h } = useWindowDimensions(), focused = useIsFocused();
  const from = ANCHORS[last ?? anchor], to = ANCHORS[anchor];
  const x = useSharedValue((from[0] * w) / 100), y = useSharedValue((from[1] * h) / 100);
  useEffect(() => {
    if (!focused) return;
    const px = (to[0] * w) / 100, py = (to[1] * h) / 100;
    if (still || last === null || last === anchor) { x.value = px; y.value = py; }
    else {
      const f = ANCHORS[last];
      x.value = (f[0] * w) / 100; y.value = (f[1] * h) / 100;
      x.value = withTiming(px, timing("glow")); y.value = withTiming(py, timing("glow"));
    }
    last = anchor;
  }, [focused, anchor, w, h, still, to, x, y]);
  const move = useAnimatedStyle(() => ({ transform: [{ translateX: x.value }, { translateY: y.value }] }));
  // the ellipse: 110% of the screen's width and 70% of its height to each side of its centre
  const rx = w * 1.1, ry = h * 0.7;
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { backgroundColor: t.c.bg, overflow: "hidden" }]}>
      <Animated.View style={[{ position: "absolute", left: w / 2 - rx, top: h / 2 - ry }, move]}>
        <Svg width={rx * 2} height={ry * 2}>
          <Defs><RadialGradient id="glow" cx="50%" cy="50%" rx="50%" ry="50%"><Stop offset="0" stopColor={t.glow} /><Stop offset="0.6" stopColor={t.c.bg} /></RadialGradient></Defs>
          <Rect width={rx * 2} height={ry * 2} fill="url(#glow)" />
        </Svg>
      </Animated.View>
    </View>
  );
}
