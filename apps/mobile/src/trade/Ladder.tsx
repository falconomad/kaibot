// The trade's prices on one vertical scale (the web's Ladder): the zones and the price lines grow from the left, then
// their labels fade in.
import { useEffect, useState } from "react";
import { View } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withDelay, withTiming } from "react-native-reanimated";
import Svg, { Line, Path, Rect } from "react-native-svg";
import { LADDER, type LadderKey, ladder } from "@kaibot/shared/tradeview";
import type { Trade } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { T } from "../ui/Text";
import { timing, useStill } from "../ui/motion";

const H = LADDER.H + 10;
export function Ladder({ t: trade }: { t: Trade }) {
  const t = useTheme(), still = useStill(), l = ladder(trade), [w, setW] = useState(0), k = w / LADDER.W, grow = useSharedValue(0), words = useSharedValue(0);
  useEffect(() => {
    if (!w) return;
    grow.set(still ? 1 : withTiming(1, timing("grow"))); words.set(still ? 1 : withDelay(t.duration.grow / 2, withTiming(1, timing("slow"))));
  }, [w, still, grow, words, t.duration.grow]);
  const mask = useAnimatedStyle(() => ({ width: 125 * k * grow.get() })), fade = useAnimatedStyle(() => ({ opacity: words.get() }));
  const ink: Record<LadderKey, string> = { target: t.c.gain, entry: t.c.ink, stop: t.c.loss, exit: t.c.sea };
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={l.label} onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ width: "100%", maxWidth: 320, aspectRatio: LADDER.W / H }}>
      {w > 0 && <>
        <Animated.View style={[{ position: "absolute", left: 0, top: 0, bottom: 0, overflow: "hidden" }, mask]}>
          <Svg width={w} height={H * k} viewBox={`0 0 ${LADDER.W} ${H}`}>
            {l.risk && <Rect x={0} y={l.risk.y} width={100} height={l.risk.h} fill={t.c.loss} opacity={0.1} />}
            {l.reward && <Rect x={0} y={l.reward.y} width={100} height={l.reward.h} fill={t.c.gain} opacity={0.1} />}
            {l.placed.map((p) => <Line key={p.k} x1={0} x2={110} y1={p.y} y2={p.y} stroke={ink[p.k]} strokeWidth={p.k === "exit" ? 2 : 1.5} strokeDasharray={p.k === "exit" ? "4 3" : undefined} />)}
            {l.placed.map((p) => <Path key={`${p.k}-l`} d={`M110,${p.y} L124,${p.ly}`} stroke={t.c.line} fill="none" />)}
          </Svg>
        </Animated.View>
        <Animated.View style={[{ position: "absolute", left: 128 * k, right: 0, top: 0 }, fade]}>
          {l.placed.map((p) => <T key={p.k} size="cap" maxFontSizeMultiplier={1.1} style={{ position: "absolute", fontSize: 13 * k, lineHeight: 18 * k, top: (p.ly - 9) * k }}>{p.text}</T>)}
        </Animated.View>
      </>}
    </View>
  );
}
