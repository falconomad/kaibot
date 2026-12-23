import type { ReactNode } from "react";
import type { StyleProp, ViewStyle } from "react-native";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { type Size, T } from "./Text";

export type ButtonKind = "plain" | "primary" | "danger" | "destructive" | "link";
export interface ButtonProps { label: string; onPress?: () => void; /** the finger goes down, and is lifted or slides off */ onPressIn?: () => void; onPressOut?: () => void; kind?: ButtonKind; /** the same as kind="primary" */ primary?: boolean; disabled?: boolean; busy?: boolean;
  /** 44 high instead of 52 */ small?: boolean; /** the label's size; the web's plain 44 px button has "md" */ text?: Size; /** the row's full width */ full?: boolean; icon?: ReactNode; /** it opens another page: an arrow after the words */ go?: boolean; hint?: string; accessibilityLabel?: string; testID?: string; style?: StyleProp<ViewStyle> }
/** The web's buttons (app.css `button`): a pill with a hairline; `primary` the blue fill, `danger` a red outline,
 *  `destructive` the red fill of a button that sells or ends something. */
export function Button({ label, onPress, onPressIn, onPressOut, kind, primary, disabled, busy, small, text, full, icon, go, hint, accessibilityLabel, testID, style }: ButtonProps) {
  const t = useTheme(), k = kind ?? (primary ? "primary" : "plain");
  if (k === "link")
    return (
      <Press onPress={onPress} disabled={disabled || busy} accessibilityRole="link" accessibilityHint={hint} accessibilityLabel={accessibilityLabel ?? label} testID={testID} style={[{ flexDirection: "row", alignItems: "center", gap: 2, minHeight: t.size.tap, alignSelf: "flex-start" }, style]}>
        <T size="sm" weight="500" tone="accent" style={{ textDecorationLine: "underline", flexShrink: 1 }}>{label}</T>{go && <Icon d="chevron" size={16} stroke={2.2} color={t.c.accentText} />}
      </Press>
    );
  const [bg, line, ink] = { plain: [t.c.surface2, t.c.control, t.c.text], primary: [t.c.accent, t.c.accent, t.c.onSea], danger: ["transparent", t.c.lossLine, t.c.loss],
    destructive: [t.c.loss, t.c.loss, t.c.bg] }[k];
  return (
    <Press onPress={onPress} onPressIn={onPressIn} onPressOut={onPressOut} disabled={disabled || busy} accessibilityState={{ disabled: !!(disabled || busy), busy: !!busy }} accessibilityHint={hint} accessibilityLabel={accessibilityLabel ?? label} testID={testID}
      style={[{ minHeight: small ? t.size.tap : t.size.btn, borderRadius: t.radius.pill, borderWidth: 1, borderColor: line, backgroundColor: bg, paddingHorizontal: t.space[5], paddingVertical: t.space[2],
        flexDirection: "row", alignItems: "center", justifyContent: "center", gap: t.space[2], alignSelf: full ? "stretch" : "flex-start" }, style]}>
      {icon}<T size={text ?? (small ? "sm" : "md")} weight="600" style={{ color: ink, textAlign: "center", flexShrink: 1 }}>{label}</T>{go && <Icon d="chevron" size={18} stroke={2.2} color={ink} />}
    </Press>
  );
}
