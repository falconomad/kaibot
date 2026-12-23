import { type ComponentProps, useState } from "react";
import { TextInput, View } from "react-native";
import { useTheme } from "../theme";
import { MAX_SCALE, T } from "./Text";
import { face, fontBox } from "./platform";

/** A text field with its label above and its help or error below (at least 52 high; 17 px text, so an iPhone never zooms). */
export function Field({ label, help, error, hideLabel = false, style, onFocus, onBlur, ...rest }: ComponentProps<typeof TextInput> & { label: string; help?: string; error?: string | null; hideLabel?: boolean }) {
  const t = useTheme(), [on, setOn] = useState(false);
  return (
    <View style={{ gap: t.space[1] }}>
      {!hideLabel && <T size="sm" weight="600" accessibilityElementsHidden importantForAccessibility="no">{label}</T>}
      <TextInput accessibilityLabel={label} accessibilityHint={error ?? help} placeholderTextColor={t.c.text3} selectionColor={t.c.accent} maxFontSizeMultiplier={MAX_SCALE} keyboardAppearance={t.scheme}
        onFocus={(e) => { setOn(true); onFocus?.(e); }} onBlur={(e) => { setOn(false); onBlur?.(e); }} {...rest}
        style={[fontBox, { minHeight: t.size.btn, paddingHorizontal: t.space[4], borderRadius: t.radius.input, borderWidth: on ? 2 : 1, borderColor: error ? t.c.fail : on ? t.c.focus : t.c.control, backgroundColor: t.c.bg, color: t.c.text, fontSize: t.type.md, fontFamily: face("400") }, style]} />
      {error ? <T size="sm" tone="fail" accessibilityRole="alert">{error}</T> : help ? <T size="sm" tone="text2">{help}</T> : null}
    </View>
  );
}
