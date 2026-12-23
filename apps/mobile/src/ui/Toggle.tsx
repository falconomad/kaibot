import { useEffect } from "react";
import { Pressable, View } from "react-native";
import Animated, { interpolateColor, useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import { useTheme } from "../theme";
import { T } from "./Text";
import { timing, useStill } from "./motion";
import { buzz } from "./platform";

/** The web's switch, 48 by 28 on a 44 px target: blue when on. `name` is read aloud. */
export function Toggle({ on, onChange, name, disabled = false }: { on: boolean; onChange: (on: boolean) => void; name: string; disabled?: boolean }) {
  const t = useTheme(), still = useStill(), v = useSharedValue(on ? 1 : 0);
  useEffect(() => { v.set(still ? Number(on) : withTiming(Number(on), timing("move"))); }, [on, still, v]);
  const track = useAnimatedStyle(() => ({ backgroundColor: interpolateColor(v.get(), [0, 1], [t.c.control, t.c.sea]) }));
  const knob = useAnimatedStyle(() => ({ transform: [{ translateX: v.get() * 18 }], backgroundColor: interpolateColor(v.get(), [0, 1], [t.c.ink, t.c.onSea]) }));
  return (
    <Pressable accessibilityRole="switch" accessibilityState={{ checked: on, disabled }} accessibilityLabel={name} disabled={disabled} hitSlop={{ left: 8, right: 8 }}
      onPress={() => { buzz("toggle"); onChange(!on); }} style={{ width: 48, height: t.size.tap, justifyContent: "center", opacity: disabled ? 0.45 : 1 }}>
      <Animated.View style={[{ height: 28, borderRadius: 14, justifyContent: "center", paddingHorizontal: 4 }, track]}><Animated.View style={[{ width: 22, height: 22, borderRadius: 11 }, knob]} /></Animated.View>
    </Pressable>
  );
}
/** A line with its switch at the right; the whole line's words name it. */
export function ToggleRow({ label, sub, on, onChange, disabled }: { label: string; sub?: string; on: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[4], minHeight: t.size.tap }}>
      <View style={{ flex: 1 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><T weight="500">{label}</T>{sub ? <T size="sm" tone="text2">{sub}</T> : null}</View>
      <Toggle on={on} onChange={onChange} name={sub ? `${label}. ${sub}` : label} disabled={disabled} />
    </View>
  );
}
