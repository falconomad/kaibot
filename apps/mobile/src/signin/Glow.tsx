// The blue light behind sign-in and /register (app.css, body[data-glow="signin"]::before); every other page is plain (owner,
// 23 Dec 2026). One soft ellipse that runs out into the page's own colour: it sweeps into the bottom-left corner in
// 600 ms, then makes the web's slow round (kb-glow-drift, 16 s). With reduced motion it stands still.
import { useEffect } from "react";
import { StyleSheet, View, useWindowDimensions } from "react-native";
import Animated, { Easing, cancelAnimation, interpolate, useAnimatedStyle, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";
import { ANCHORS } from "@kaibot/shared/glow";
import { duration } from "@kaibot/shared/tokens";
import { useTheme } from "../theme";
import { timing, useStill } from "../ui/motion";

const FINE = 8;
const [AX, AY] = ANCHORS.signin;
export function Glow() {
  const t = useTheme(), still = useStill(), { width: w, height: h } = useWindowDimensions();
  const away = useSharedValue(still ? 0 : 1), round = useSharedValue(0);
  useEffect(() => {
    if (still) { away.set(0); round.set(0); return; }
    away.set(withTiming(0, timing("glow")));
    round.set(withRepeat(withTiming(1, { duration: duration.drift, easing: Easing.linear }), -1));
    return () => { cancelAnimation(away); cancelAnimation(round); };
  }, [still, away, round]);
  const move = useAnimatedStyle(() => {
    const k = round.get(), at = k < 0.3 ? k / 0.3 : k < 0.65 ? 1 + (k - 0.3) / 0.35 : 2 + (k - 0.65) / 0.35; // the web's stops: 0, 30%, 65%, 100%
    const leg = Math.floor(at), p = leg + (1 - Math.cos((at - leg) * Math.PI)) / 2; // eased from stop to stop
    const s = interpolate(p, [0, 1, 2, 3], [1, 1.2, 1.05, 1]); // in CSS `scale` also stretches the way to the corner
    return { transform: [{ translateX: ((s * (AX - 40 * away.get()) + interpolate(p, [0, 1, 2, 3], [0, 44, 10, 0])) * w) / 100 },
      { translateY: ((s * (AY + 40 * away.get()) + interpolate(p, [0, 1, 2, 3], [0, -14, -34, 0])) * h) / 100 }, { scale: s }] };
  });
  // the ellipse: 110% of the screen's width and 70% of its height to each side of its centre
  const rx = w * 1.1, ry = h * 0.7;
  return (
    <View testID="glow" pointerEvents="none" style={[StyleSheet.absoluteFill, { backgroundColor: t.c.bg, overflow: "hidden" }]}>
      <Animated.View style={[{ position: "absolute", left: w / 2 - rx, top: h / 2 - ry }, move]}>
        {/* drawn small and stretched: a soft light needs no more, and a phone would paint nine million points */}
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
