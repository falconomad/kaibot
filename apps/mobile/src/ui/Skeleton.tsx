import { LinearGradient } from "expo-linear-gradient";
import { useEffect, useState } from "react";
import { type DimensionValue, StyleSheet, View } from "react-native";
import Animated, { Easing, useAnimatedStyle, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";
import { useTheme } from "../theme";
import { T, type TProps, lineOf } from "./Text";
import { useArrival, useGrey } from "./arrive";
import { useStill } from "./motion";

/** A placeholder in the shape of what is loading: a line of text, a row (box), a card, a chip. A soft band of light passes
 *  over it, as on the web (owner, 24 Dec 2026); with Reduce Motion it is a still grey block. */
export function Bar({ w = "100%", h = 14, s = "line", raised = false }: { /** on a card that is surface2 itself, where a bar in that colour is not seen */ raised?: boolean; w?: DimensionValue; h?: DimensionValue; s?: "line" | "box" | "card" | "chip" }) {
  const t = useTheme(), still = useStill(), at = useSharedValue(-1), wide = useSharedValue(0), band = raised ? t.c.surface2 : t.c.line;
  useGrey();
  useEffect(() => { if (!still) at.set(withRepeat(withTiming(1, { duration: t.duration.breathe, easing: Easing.inOut(Easing.ease) }), -1)); }, [at, still, t.duration.breathe]);
  const wave = useAnimatedStyle(() => ({ transform: [{ translateX: at.get() * wide.get() }], opacity: wide.get() ? 1 : 0 })); // unseen until its width is known
  return (
    <View onLayout={(e) => wide.set(e.nativeEvent.layout.width)} style={{ width: w, height: h, overflow: "hidden", borderRadius: { line: t.radius.tag, box: t.radius.row, card: t.radius.card, chip: t.radius.pill }[s], backgroundColor: raised ? t.c.line : t.c.surface2 }}>
      {!still && <Animated.View testID="wave" style={[StyleSheet.absoluteFill, wave]}><LinearGradient colors={[`${band}00`, band, `${band}00`]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }} style={{ flex: 1 }} /></Animated.View>}
    </View>
  );
}
/** Words on their way: one grey bar per line they take, .72 of the text's height in the middle of its line, so two lines
 *  never touch. The words hold the height and are not read or seen. */
export function Ghost({ children, raised, ...rest }: TProps & { children: string; raised?: boolean }) {
  const t = useTheme(), step = rest.size ?? "md", px = t.type[step];
  // until the phone has said where its lines are (a frame), one bar on the first
  const [lines, setLines] = useState<{ y: number; width: number | "100%"; height: number }[]>([{ y: 0, width: "100%", height: lineOf(step, px) }]);
  return (
    <View style={{ alignSelf: "flex-start", maxWidth: "100%" }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <T {...rest} style={{ opacity: 0 }} onTextLayout={(e) => setLines(e.nativeEvent.lines.map(({ y, width, height }) => ({ y, width, height })))}>{children}</T>
      {lines.map((l, i) => <View key={i} testID="ghost-line" style={{ position: "absolute", left: 0, top: l.y, width: l.width, height: l.height, justifyContent: "center" }}><Bar h={Math.min(l.height, px * 0.72)} raised={raised} /></View>)}
    </View>
  );
}
/** Words in the room of `room`, the longest they can be: the unseen words hold the height. */
export function Kept({ children, room, size }: { children: string; room: string; size: "sm" | "cap" }) {
  return (
    <Animated.View entering={useArrival()}><View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><T size={size} style={{ opacity: 0 }}>{room}</T></View>
      <T size={size} tone="text2" style={{ position: "absolute", top: 0, left: 0, right: 0 }}>{children}</T></Animated.View>
  );
}
export function Skeleton({ variant = "list", what, titled = false }: { /** the page's name stands over it: no bar for it */ titled?: boolean; variant?: "list" | "detail"; what?: string }) {
  const t = useTheme();
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel={what ? `Loading ${what}` : "Loading"} style={{ gap: t.space[4] }}>
      {variant === "detail" ? <><Bar w={120} /><Bar h={132} s="card" /><Bar h={280} s="card" /><Bar h={96} s="card" /></>
        : <>{!titled && <Bar w={200} h={32} />}<Bar w={250} h={48} s="chip" />{[0, 1, 2, 3, 4].map((i) => <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: t.space[4] }}><Bar w={43} h={43} s="box" /><View style={{ flex: 1 }}><Bar h={16} /></View><Bar w={80} h={16} /></View>)}</>}
    </View>
  );
}
