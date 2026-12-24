import { useEffect } from "react";
import { type DimensionValue, View } from "react-native";
import Animated, { Easing, useAnimatedStyle, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";
import { useTheme } from "../theme";
import { T, type TProps } from "./Text";
import { useStill } from "./motion";

/** A placeholder in the shape of what is loading: a line of text, a row (box), a card, a chip. It breathes, as on the web. */
export function Bar({ w = "100%", h = 14, s = "line" }: { w?: DimensionValue; h?: DimensionValue; s?: "line" | "box" | "card" | "chip" }) {
  const t = useTheme(), still = useStill(), o = useSharedValue(1);
  useEffect(() => { if (!still) o.set(withRepeat(withTiming(0.55, { duration: t.duration.breathe / 2, easing: Easing.inOut(Easing.ease) }), -1, true)); }, [o, still, t.duration.breathe]);
  const style = useAnimatedStyle(() => ({ opacity: o.get() }));
  return <Animated.View style={[{ width: w, height: h, borderRadius: { line: t.radius.tag, box: t.radius.row, card: t.radius.card, chip: t.radius.pill }[s], backgroundColor: t.c.surface2 }, style]} />;
}
/** Words on their way: a grey block as long and as high as the words it stands for, which are not read or seen. */
export function Ghost({ children, ...rest }: TProps & { children: string }) {
  return (
    <View style={{ alignSelf: "flex-start", maxWidth: "100%" }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <View style={{ position: "absolute", top: 2, bottom: 2, left: 0, right: 0 }}><Bar h="100%" /></View>
      <T {...rest} style={{ opacity: 0 }}>{children}</T>
    </View>
  );
}
/** Words in the room of `room`, the longest they can be: the unseen words hold the height. */
export function Kept({ children, room, size }: { children: string; room: string; size: "sm" | "cap" }) {
  return (
    <View><View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><T size={size} style={{ opacity: 0 }}>{room}</T></View>
      <T size={size} tone="text2" style={{ position: "absolute", top: 0, left: 0, right: 0 }}>{children}</T></View>
  );
}
export function Skeleton({ variant = "list", what, titled = false }: { /** the page's name stands over it: no bar for it */ titled?: boolean; variant?: "dashboard" | "list" | "detail"; what?: string }) {
  const t = useTheme();
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel={what ? `Loading ${what}` : "Loading"} style={{ gap: t.space[4] }}>
      {variant === "dashboard" ? <><Bar w={150} /><Bar w={260} h={44} s="box" /><Bar w={220} h={24} s="chip" /><Bar h={72} s="box" /><Bar h={230} s="card" /><Bar h={72} s="box" /><Bar h={72} s="box" /></>
        : variant === "detail" ? <><Bar w={120} /><Bar h={132} s="card" /><Bar h={280} s="card" /><Bar h={96} s="card" /></>
        : <>{!titled && <Bar w={200} h={32} />}<Bar w={250} h={48} s="chip" />{[0, 1, 2, 3, 4].map((i) => <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: t.space[4] }}><Bar w={43} h={43} s="box" /><View style={{ flex: 1 }}><Bar h={16} /></View><Bar w={80} h={16} /></View>)}</>}
    </View>
  );
}
