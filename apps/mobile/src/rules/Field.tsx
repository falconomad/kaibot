import type { TextStyle } from "react-native";
import { useTheme } from "../theme";
import { MAX_SCALE } from "../ui/Text";
import { face, fontBox } from "../ui/platform";

/** The look of every text field of the Rules screens: 17 px (an iPhone does not zoom), a hairline, the page's own ground. */
export function useField() {
  const t = useTheme();
  const style: TextStyle = { ...fontBox, fontFamily: face("400"), fontSize: t.type.md, color: t.c.text, backgroundColor: t.c.bg, borderWidth: 1, borderColor: t.c.control, borderRadius: t.radius.input, minHeight: t.size.tap, paddingHorizontal: t.space[4], paddingVertical: t.space[2] };
  return { style, placeholderTextColor: t.c.text3, selectionColor: t.c.accent, maxFontSizeMultiplier: MAX_SCALE, keyboardAppearance: t.scheme };
}
