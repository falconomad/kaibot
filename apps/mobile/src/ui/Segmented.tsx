import { ScrollView, View } from "react-native";
import { useTheme } from "../theme";
import { Press } from "./Press";
import { groove } from "./soft";
import { T } from "./Text";
import { buzz } from "./platform";

/** A row of choices, one selected (the web's `.seg`): the chosen one is a raised thumb in a groove. `scroll`: more choices than
 *  the width holds. `tabs`: it switches what the page shows below it. */
export function Segmented<K extends string>({ label, items, value, onChange, scroll = false, tabs = false, dense = false, pages = false, full = false }: { label: string; items: readonly (readonly [K, string])[]; value: K; onChange: (k: K) => void;
  scroll?: boolean; tabs?: boolean; /** less room at the sides, for two controls on one row */ dense?: boolean; /** the segments are pages (the web's SegLinks): lighter words */ pages?: boolean; /** the row's whole width, in equal parts */ full?: boolean }) {
  const t = useTheme();
  const row = (
    <View accessibilityRole={tabs ? "tablist" : "radiogroup"} accessibilityLabel={label} style={[groove(t), { gap: dense ? 0 : t.space[1], alignSelf: full ? "stretch" : "flex-start" }]}>
      {items.map(([k, text]) => {
        const on = value === k;
        return (
          <Press key={k} face={on ? "thumb" : undefined} accessibilityRole={tabs ? "tab" : "radio"} accessibilityState={{ selected: on, checked: on }} accessibilityLabel={text} onPress={() => { if (!on) { buzz("tick"); onChange(k); } }}
            style={{ flex: full ? 1 : undefined, minHeight: t.size.tap, minWidth: t.size.tap, paddingHorizontal: dense ? t.space[2] : t.space[4], borderRadius: t.radius.pill, justifyContent: "center", alignItems: "center" }}>
            <T size="sm" weight={pages && !on ? "400" : "600"} style={{ color: on ? t.c.text : t.c.text2 }}>{text}</T>
          </Press>
        );
      })}
    </View>
  );
  return scroll ? <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}>{row}</ScrollView> : row;
}
