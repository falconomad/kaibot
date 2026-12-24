import { View } from "react-native";
import { useTheme } from "../theme";
import { Press } from "./Press";
import { T } from "./Text";
import { buzz } from "./platform";

/** Two or three pages of one segment as an underlined pair (the web's components/UnderTabs.tsx: My lists | Themes under
 *  Rules | Lists), so that two rows of equal pills never stand under each other. */
export function UnderTabs<K extends string>({ label, items, value, onChange }: { label: string; items: readonly (readonly [K, string])[]; value: K; onChange: (k: K) => void }) {
  const t = useTheme();
  return (
    <View accessibilityRole="tablist" accessibilityLabel={label} style={{ flexDirection: "row", gap: t.space[6], borderBottomWidth: 1, borderBottomColor: t.c.line }}>
      {items.map(([k, text]) => { const on = value === k; return (
        <Press key={k} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={text} onPress={() => { if (!on) { buzz("tick"); onChange(k); } }} style={{ minHeight: t.size.tap, minWidth: t.size.tap, justifyContent: "center", alignItems: "center" }}>
          <T size="sm" weight={on ? "600" : "500"} tone={on ? "text" : "text2"}>{text}</T>
          {on && <View style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 3, borderRadius: 2, backgroundColor: t.c.accent }} />}
        </Press>); })}
    </View>
  );
}
