import type { ReactNode } from "react";
import { Pressable, type PressableProps, type StyleProp, type ViewStyle } from "react-native";
import { useTheme } from "../theme";
import { pressed as look } from "./platform";
import { type Face, face as draw } from "./soft";

/** Anything that is tapped: the web's press state on both phones (platform.ts). `scale`: how far it shrinks. `face`: it is a
 *  button and looks raised (soft.ts); without one it is a row, a tile or a bare icon and stays flat. */
export function Press({ style, scale, face, disabled, children, ...rest }: Omit<PressableProps, "style" | "children"> & { style?: StyleProp<ViewStyle>; scale?: number; face?: Face; children?: ReactNode }) {
  const t = useTheme();
  return (
    <Pressable accessibilityRole="button" disabled={disabled} accessibilityState={{ disabled: !!disabled }} {...rest}
      style={({ pressed }) => [style, face && draw(t, face, pressed, !!disabled), look(pressed && !disabled, scale), face && pressed && { opacity: 1 }, disabled && { opacity: 0.45 }]}>{children}</Pressable>
  );
}
