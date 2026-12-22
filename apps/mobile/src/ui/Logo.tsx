// The wordmark, from Design's own files (packages/shared/src/logofiles.ts, read by the web's brand/mark.ts): nothing is
// redrawn. Once per app start its point pops in, as on the web; with reduced motion it is simply there.
import { useEffect } from "react";
import { View } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withDelay, withTiming } from "react-native-reanimated";
import Svg, { Path } from "react-native-svg";
import { BRAND } from "@kaibot/shared/brand";
import { wordDark, wordLight } from "@kaibot/shared/logofiles";
import { circle, parseMark } from "@kaibot/shared/mark";
import { useTheme } from "../theme";
import { timing, useStill } from "./motion";

const MARK = { dark: parseMark(wordDark), light: parseMark(wordLight) };
const POINT = 6; // Design's file: the point on the i is the seventh path (the web's ROLES.word.point)
let played = false;

export function Logo({ size = 20 }: { size?: number }) {
  const t = useTheme(), still = useStill(), m = MARK[t.scheme], [x, y, w, h] = m.box;
  const width = (size * w) / h, at = circle(m.parts[POINT].d)!, k = size / h;
  const pop = useSharedValue(played || still ? 1 : 0);
  useEffect(() => { if (!played && !still) pop.value = withDelay(560, withTiming(1, timing("point", "easePop"))); played = true; }, [pop, still]);
  const style = useAnimatedStyle(() => ({ transform: [{ scale: pop.value }] }));
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={BRAND} style={{ width, height: size }}>
      <Svg width={width} height={size} viewBox={`${x} ${y} ${w} ${h}`}>
        {m.parts.map((p, i) => i === POINT ? null : <Path key={i} d={p.d} fill={p.fill} fillRule={p.evenodd ? "evenodd" : "nonzero"} transform={`translate(${m.shift[0]} ${m.shift[1]})`} />)}
      </Svg>
      <Animated.View style={[{ position: "absolute", left: (at.c[0] + m.shift[0] - x - at.r) * k, top: (at.c[1] + m.shift[1] - y - at.r) * k, width: at.r * 2 * k, height: at.r * 2 * k, borderRadius: at.r * k, backgroundColor: m.parts[POINT].fill }, style]} />
    </View>
  );
}
