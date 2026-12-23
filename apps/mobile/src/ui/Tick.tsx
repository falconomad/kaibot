import { useEffect, useRef, useState, type ReactNode } from "react";
import Animated, { useAnimatedStyle, useSharedValue, withSequence, withTiming } from "react-native-reanimated";
import { TICK_IN_MS, TICK_OUT_MS, tickDir } from "@kaibot/shared/tick";
import { useTheme } from "../theme";
import { useStill } from "./motion";

/** Behind a figure that moved, a wash in the gain or loss tint comes in (120 ms) and fades (560 ms), as on the web. A
 *  change of source (`from`: live prices, the engine's row, a close) is not a move of the market: no wash. */
export function Tick({ value, from, end = false, soft = false, children }: { value: number | null | undefined; from?: string; /** a column that ends at the right */ end?: boolean; /** a figure inside a sentence: a lighter wash */ soft?: boolean; children: ReactNode }) {
  const t = useTheme(), still = useStill(), o = useSharedValue(0), was = useRef({ value, from }), [up, setUp] = useState(true);
  useEffect(() => {
    const dir = was.current.from === from ? tickDir(was.current.value, value) : null;
    was.current = { value, from };
    if (!dir || still) return;
    setUp(dir === "up");
    o.set(withSequence(withTiming(soft ? 0.6 : 1, { duration: TICK_IN_MS }), withTiming(0, { duration: TICK_OUT_MS })));
  }, [value, from, still, soft, o]);
  const wash = useAnimatedStyle(() => ({ opacity: o.get() }));
  return (
    <Animated.View style={{ alignSelf: end ? "flex-end" : "flex-start" }}>
      <Animated.View pointerEvents="none" style={[{ position: "absolute", left: -4, right: -4, top: -1, bottom: -1, borderRadius: t.radius.tag, backgroundColor: up ? t.c.upTint : t.c.downTint }, wash]} />
      {children}
    </Animated.View>
  );
}
