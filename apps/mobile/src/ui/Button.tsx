import { Pressable, type PressableProps } from "react-native";
import { useTheme } from "../theme";
import { T } from "./Text";

/** A 52 px button (the web's --btn); `primary` is the accent fill. At least 44 px to tap, as everywhere. */
export function Button({ label, primary = false, disabled, ...rest }: PressableProps & { label: string; primary?: boolean }) {
  const t = useTheme();
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ disabled: !!disabled }} disabled={disabled} {...rest}
      style={({ pressed }) => ({ minHeight: t.size.btn, borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center",
        paddingHorizontal: t.space[5], opacity: disabled ? 0.5 : pressed ? 0.8 : 1,
        backgroundColor: primary ? t.c.accent : t.c.surface2 })}>
      <T weight="600" style={{ color: primary ? t.c.onSea : t.c.text }}>{label}</T>
    </Pressable>
  );
}
