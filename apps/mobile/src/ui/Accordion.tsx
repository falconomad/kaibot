import { LinearGradient } from "expo-linear-gradient";
import { type ReactNode, useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import { type Tone, useTheme } from "../theme";
import { TChip } from "./Card";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";
import { timing, useStill } from "./motion";

/** A part that opens in place (the web's Accordion): its title, a muted hint, a chevron that turns. `tone`: a filled one. */
export function Accordion({ title, hint, children, open: first = false, tone, chip = tone, d, testID }: { title: string; hint?: string; children: ReactNode; open?: boolean; tone?: Tone; /** the icon square's own tone, on a plain one */ chip?: Tone; d?: string; testID?: string }) {
  const t = useTheme(), still = useStill(), [open, setOpen] = useState(first), c = tone ? t.tone(tone) : null, r = useSharedValue(first ? 1 : 0);
  useEffect(() => { r.set(still ? Number(open) : withTiming(Number(open), timing("base"))); }, [open, r, still]);
  const turn = useAnimatedStyle(() => ({ transform: [{ rotate: `${r.get() * 90}deg` }] }));
  return (
    <View testID={testID} style={{ borderWidth: 1, borderColor: c?.l ?? t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface, overflow: "hidden" }}>
      {c && <LinearGradient colors={[c.f, c.t]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={StyleSheet.absoluteFill} />}
      <Press scale={0.99} onPress={() => setOpen(!open)} accessibilityState={{ expanded: open }} accessibilityLabel={hint ? `${title}, ${hint}` : title} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.row, paddingHorizontal: t.space[5], paddingVertical: t.space[3] }}>
        {d && <TChip d={d} tone={chip} size={chip === tone ? undefined : 36} />}
        <View style={{ flex: 1, flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: t.space[3] }}><T weight="600">{title}</T>{hint && <T size="sm" tone="text2">{hint}</T>}</View>
        <Animated.View style={turn}><Icon d="chevron" size={18} /></Animated.View>
      </Press>
      {open && <View style={{ paddingHorizontal: t.space[5], paddingBottom: t.space[5], gap: t.space[3] }}>{children}</View>}
    </View>
  );
}
