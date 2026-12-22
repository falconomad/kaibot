// The round button that acts only when it is held to the end (the web's lock sheet): a ring fills while the finger is on it,
// letting go early cancels. It buzzes at the start and when it is through. A screen that uses it also gives a plain button for
// the same act: not everybody can hold. Nothing here sends twice; the screen's own guard stays the last word.
import { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, View } from "react-native";
import Animated, { Easing, useAnimatedProps, useSharedValue, withTiming } from "react-native-reanimated";
import Svg, { Circle } from "react-native-svg";
import { type HueColours, useTheme } from "../theme";
import { Icon } from "./Icon";
import { T } from "./Text";
import { useStill } from "./motion";
import { buzz } from "./platform";

const Ring = Animated.createAnimatedComponent(Circle);
const R = 61, LONG = 2 * Math.PI * R;
export function HoldButton({ ms, onHeld, label, words, holding, icon, hue, disabled = false }: { ms: number; onHeld: () => void; /** for a screen reader */ label: string; words: string; /** the words while it is held */ holding: string;
  icon: string; hue: HueColours; disabled?: boolean }) {
  const t = useTheme(), still = useStill(), [on, setOn] = useState(false), fill = useSharedValue(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null), act = useRef(onHeld);
  useEffect(() => { act.current = onHeld; });
  const release = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null; setOn(false); fill.value = withTiming(0, { duration: 120 });
  }, [fill]);
  useEffect(() => { if (disabled && timer.current) release(); }, [disabled, release]);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  const hold = () => {
    if (disabled || timer.current) return;
    setOn(true); buzz("toggle");
    if (!still) fill.value = withTiming(1, { duration: ms, easing: Easing.linear });
    timer.current = setTimeout(() => { release(); buzz("lock"); act.current(); }, ms);
  };
  const ring = useAnimatedProps(() => ({ strokeDashoffset: LONG * (1 - fill.value) }));
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled }} disabled={disabled} onPressIn={hold} onPressOut={release}
      style={{ width: 132, height: 132, alignSelf: "center", alignItems: "center", justifyContent: "center", opacity: disabled ? 0.45 : 1 }}>
      <Svg width={132} height={132} viewBox="0 0 132 132" style={{ position: "absolute", transform: [{ rotate: "-90deg" }] }}>
        <Circle cx={66} cy={66} r={R} stroke={t.c.lineStrong} strokeWidth={9} fill="none" />
        <Ring cx={66} cy={66} r={R} stroke={hue.h} strokeWidth={9} fill="none" strokeDasharray={`${LONG} ${LONG}`} animatedProps={ring} />
      </Svg>
      <View style={{ width: 100, height: 100, borderRadius: 50, backgroundColor: hue.ht, alignItems: "center", justifyContent: "center", gap: t.space[1] }}>
        <Icon d={icon} size={28} color={hue.h} /><T size="cap" maxFontSizeMultiplier={1.15} style={{ textAlign: "center" }}>{on ? holding : words}</T>
      </View>
    </Pressable>
  );
}
