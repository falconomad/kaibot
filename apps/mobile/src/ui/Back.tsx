// The one way back (owner, 23 Dec 2026: "this back button is barely visible"), as on the web (components/Back.tsx): a drawn
// arrow in a quiet 40 px disc at the page's left edge, in a 44 px target, with the page's title beside it.
import { router } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";

/** `label`: the page it goes to; spoken ("Back to Rules"), and shown only when no title stands beside the button. Without
 *  `onPress` it goes to where the owner came from, or to `to` when the page was opened on its own. */
export function Back({ label, to, onPress, children }: { label: string; to?: string; onPress?: () => void; children?: ReactNode }) {
  const t = useTheme(), [down, setDown] = useState(false), [focus, setFocus] = useState(false);
  const leave = () => { if (router.canGoBack()) router.back(); else router.replace((to ?? "/") as never); };
  const button = (
    <Press accessibilityRole="link" accessibilityLabel={label === "Cancel" ? label : `Back to ${label}`} onPress={onPress ?? leave} onPressIn={() => setDown(true)} onPressOut={() => setDown(false)} onFocus={() => setFocus(true)} onBlur={() => setFocus(false)} scale={0.94}
      style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: t.space[2], minWidth: t.size.tap, minHeight: t.size.tap, paddingHorizontal: 2, marginLeft: -2 }}>
      <View testID="back-disc" style={{ width: 40, height: 40, borderRadius: 20, borderWidth: focus ? 2 : 1, borderColor: focus ? t.c.focus : t.c.lineStrong, backgroundColor: down ? t.c.surface2 : t.c.surface, alignItems: "center", justifyContent: "center" }}>
        <Icon d="back" size={22} stroke={2.2} color={t.c.text} /></View>
      {!children && <T size="sm" weight="500" style={{ paddingRight: t.space[2] }}>{label}</T>}
    </Press>
  );
  // the title's first line stands in the middle of the button; a long name wraps beside it, never under it
  return children ? <View style={{ flexDirection: "row", alignItems: "flex-start", gap: t.space[2] }}>{button}<View style={{ flex: 1, minHeight: t.size.tap, paddingVertical: 5, justifyContent: "center" }}>{children}</View></View> : button;
}
