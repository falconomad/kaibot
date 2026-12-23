import type { ReactNode } from "react";
import { type StyleProp, View, type ViewStyle } from "react-native";
import { type Tone, useTheme } from "../theme";
import { Press } from "./Press";
import { Figure, type Size, T } from "./Text";

/** A gain or a loss as the web's pill: tint, hairline and tone, with the arrow and the sign. `v` decides the colour. */
export function Pill({ v, children, size = "sm" }: { v: number | null | undefined; children: ReactNode; size?: Size }) {
  const t = useTheme();
  const [bg, line] = !v ? [t.c.surface2, "transparent"] : v > 0 ? [t.c.gainTint, t.c.gainLine] : [t.c.lossTint, t.c.lossLine];
  return (
    <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", backgroundColor: bg, borderColor: line, borderWidth: 1, borderRadius: t.radius.pill, paddingVertical: size === "lg" ? t.space[1] : 1, paddingHorizontal: t.space[size === "lg" || size === "xl" ? 3 : 2] }}>
      <Figure v={v} size={size} numberOfLines={1}>{children}</Figure>
    </View>
  );
}
/** A small label (the web's `.tag`): a tone's tint and text. `dashed`: the experiment's lab-note edge. */
export function Tag({ children, tone = "grey", dashed = false, icon }: { children: ReactNode; tone?: Tone; dashed?: boolean; icon?: ReactNode }) {
  const t = useTheme(), c = t.tone(tone);
  return (
    <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: t.space[1], minHeight: 28, paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.pill, borderWidth: 1,
      borderStyle: dashed ? "dashed" : "solid", borderColor: dashed ? t.c.expLine : "transparent", backgroundColor: dashed ? t.c.expBg : c.t }}>
      {icon}<T size="cap" weight="600" style={{ color: dashed ? t.c.expText : c.c, flexShrink: 1 }}>{children}</T>
    </View>
  );
}
/** A choice or a filter: 44 high; `on` is ink on paper, as on the web. `colors`: a hue's text, tint and line. */
export function Chip({ label, on = false, onPress, icon, colors, role = "button", accessibilityLabel, disabled, small = false, style }: { label: string; /** 13 px words (the pot bar's legend) */ small?: boolean; on?: boolean; onPress?: () => void; icon?: ReactNode;
  colors?: { h: string; ht: string; hl: string }; role?: "button" | "radio" | "checkbox" | "tab"; accessibilityLabel?: string; disabled?: boolean; style?: StyleProp<ViewStyle> }) {
  const t = useTheme();
  const c = colors ? { bg: colors.ht, line: on ? colors.h : colors.hl, ink: t.c.text } : on ? { bg: t.c.text, line: t.c.text, ink: t.c.bg } : { bg: t.c.surface2, line: t.c.control, ink: t.c.text };
  return (
    <Press onPress={onPress} disabled={disabled} scale={0.92} accessibilityRole={role} accessibilityLabel={accessibilityLabel ?? label} accessibilityState={role === "radio" || role === "tab" ? { selected: on, disabled: !!disabled } : { checked: on, disabled: !!disabled }}
      style={[{ minHeight: t.size.tap, flexDirection: "row", alignItems: "center", gap: t.space[1], paddingHorizontal: t.space[small ? 2 : 3], borderRadius: t.radius.pill, borderWidth: colors && on ? 2 : 1, borderColor: c.line, backgroundColor: c.bg }, style]}>
      {icon}<T size={small ? "cap" : "sm"} weight="600" style={{ color: c.ink }}>{label}</T>
    </Press>
  );
}
