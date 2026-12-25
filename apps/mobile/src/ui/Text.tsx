// Text on the type scale (type_shape_scale.md): hero 44, xl 28, lg 20, md 17 (body), sm 15, cap 13, in Outfit. Figures
// are tabular everywhere, so money lines up. A gain or a loss is never colour alone: `Figure` adds the web's arrow.
import type { ComponentRef, Ref } from "react";
import { Text, type TextProps, type TextStyle } from "react-native";
import { useTheme } from "../theme";
import { type Weight, face, fontBox } from "./platform";

export type Size = "hero" | "xl" | "lg" | "md" | "sm" | "cap";
export type TextTone = "text" | "text2" | "text3" | "up" | "down" | "accent" | "amber" | "fail" | "ai";
/** The web's tracking per step (brand system v1), as a share of the size. */
const TRACK: Record<Size, number> = { hero: -0.035, xl: -0.03, lg: -0.01, md: 0, sm: 0, cap: 0 };
const LINE: Record<Size, number> = { hero: 1.05, xl: 1.2, lg: 1.3, md: 1.45, sm: 1.45, cap: 1.4 };
/** Text grows with the phone's own text size up to 1.3 times; layouts are checked at that size. */
export const MAX_SCALE = 1.3;

/** The height of one line of text of size `px`. */
export const lineOf = (size: Size, px: number) => Math.round(px * LINE[size]);

export interface TProps extends TextProps { size?: Size; tone?: TextTone; weight?: Weight; caps?: boolean; ref?: Ref<ComponentRef<typeof Text>> }
export function T({ size = "md", tone = "text", weight, caps = false, style, ...rest }: TProps) {
  const t = useTheme();
  const c = { text: t.c.text, text2: t.c.text2, text3: t.c.text3, up: t.c.up, down: t.c.down, accent: t.c.accentText, amber: t.c.warnText, fail: t.c.fail, ai: t.c.ai }[tone];
  const px = t.type[size];
  const base: TextStyle = { ...fontBox, color: c, fontSize: px, lineHeight: lineOf(size, px), fontVariant: ["tabular-nums"],
    letterSpacing: caps ? px * 0.08 : px * TRACK[size], fontFamily: face(weight ?? (caps ? "600" : size === "hero" || size === "xl" ? "700" : "400")) };
  return <Text maxFontSizeMultiplier={MAX_SCALE} {...rest} style={[base, caps && { textTransform: "uppercase" }, style]} />;
}
/** The colour word of a figure, as the web's fmt.tone: gain, loss or flat. */
export const toneOf = (v: number | null | undefined): "up" | "down" | "text2" => (!v ? "text2" : v > 0 ? "up" : "down");
/** A signed figure with the web's small arrow before it; screen readers hear the figure only (its sign says it). */
export function Figure({ v, children, size = "md", weight = "600", ...rest }: TProps & { v: number | null | undefined }) {
  const t = useTheme();
  const words = Array.isArray(children) ? children.join("") : String(children ?? "");
  return (
    <T size={size} weight={weight} tone={toneOf(v)} accessibilityLabel={words} {...rest}>
      {v ? <Text style={{ fontSize: t.type[size] * 0.7 }}>{v > 0 ? "\u25B2\u00A0" : "\u25BC\u00A0"}</Text> : null}{children}
    </T>
  );
}
