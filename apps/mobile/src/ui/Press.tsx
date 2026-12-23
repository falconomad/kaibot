import type { ReactNode } from "react";
import { Pressable, type PressableProps, type StyleProp, type ViewStyle } from "react-native";
import { pressed as look } from "./platform";

/** Anything that is tapped: the web's press state on both phones (platform.ts). `scale`: how far it shrinks. */
export function Press({ style, scale, disabled, children, ...rest }: Omit<PressableProps, "style" | "children"> & { style?: StyleProp<ViewStyle>; scale?: number; children?: ReactNode }) {
  return (
    <Pressable accessibilityRole="button" disabled={disabled} accessibilityState={{ disabled: !!disabled }} {...rest}
      style={({ pressed }) => [style, look(pressed && !disabled, scale), disabled && { opacity: 0.45 }]}>{children}</Pressable>
  );
}
