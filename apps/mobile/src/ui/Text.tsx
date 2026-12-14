// Text on the type scale (type_shape_scale.md): hero 44, xl 28, lg 20, md 17 (body), sm 15, cap 13. Figures are
// tabular, as the web sets them everywhere, so money lines up.
import { Text, type TextProps, type TextStyle } from "react-native";
import { useTheme } from "../theme";

type Size = "hero" | "xl" | "lg" | "md" | "sm" | "cap";
type Tone = "text" | "text2" | "text3" | "up" | "down" | "accent" | "amber" | "fail";
export function T({ size = "md", tone = "text", weight, style, ...rest }: TextProps & { size?: Size; tone?: Tone; weight?: TextStyle["fontWeight"] }) {
  const t = useTheme();
  const colour = { text: t.c.text, text2: t.c.text2, text3: t.c.text3, up: t.c.up, down: t.c.down, accent: t.c.accentText, amber: t.c.warnText, fail: t.c.fail }[tone];
  return <Text maxFontSizeMultiplier={size === "hero" ? 1.3 : 2} {...rest}
    style={[{ color: colour, fontSize: t.type[size], lineHeight: Math.round(t.type[size] * 1.3), fontVariant: ["tabular-nums"],
      fontWeight: weight ?? (size === "hero" || size === "xl" ? "600" : "400") }, style]} />;
}
/** The colour word of a figure, as the web's fmt.tone: gain, loss or flat. */
export const toneOf = (v: number | null | undefined): Tone => (!v ? "text2" : v > 0 ? "up" : "down");
