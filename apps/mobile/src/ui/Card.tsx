// The web's cards: a surface with a hairline and a 24 px corner; a filled one runs from its tone's fill into its tint.
import type { ReactNode } from "react";
import { type StyleProp, View, type ViewStyle } from "react-native";
import Animated from "react-native-reanimated";
import { type Tone, useTheme } from "../theme";
import { useArrival } from "./arrive";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";
import { flat } from "./platform";

interface CardProps { children?: ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; accessibilityLabel?: string; accessibilityHint?: string; testID?: string }
export function Card({ children, style, onPress, ...a11y }: CardProps) {
  const t = useTheme(), arrival = useArrival();
  const box: StyleProp<ViewStyle> = [flat, { backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, padding: t.space[4], gap: t.space[2] }, style];
  return onPress ? <Press onPress={onPress} style={box} {...a11y}>{children}</Press> : <Animated.View entering={arrival} style={box} {...a11y}>{children}</Animated.View>;
}
/** A small tinted square with an icon, on a fill. */
export function TChip({ d, tone = "blue", size = 28 }: { d: string; tone?: Tone; size?: number }) {
  const t = useTheme(), c = t.tone(tone);
  return (
    <View style={{ width: size, height: size, borderRadius: t.radius.tag, borderWidth: 1, borderColor: c.l, backgroundColor: `${t.c.bg}80`, alignItems: "center", justifyContent: "center" }}>
      <Icon d={d} size={Math.round(size * 0.54)} color={c.c} />
    </View>
  );
}
/** One fact in a filled card: its icon, its name, its value at the right. The first one has no line above it. */
export function Fact({ d, k, tone = "blue", first = false, children }: { d: string; k: string; tone?: Tone; first?: boolean; children: ReactNode }) {
  const t = useTheme();
  return (
    <View accessible style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.tap, paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderTopWidth: first ? 0 : 1, borderTopColor: t.tone(tone).l }}>
      <TChip d={d} tone={tone} /><T size="sm" tone="text2">{k}</T>
      <View style={{ flex: 1, alignItems: "flex-end" }}>{typeof children === "string" || Array.isArray(children) ? <T size="sm" weight="600" style={{ textAlign: "right" }}>{children}</T> : children}</View>
    </View>
  );
}
