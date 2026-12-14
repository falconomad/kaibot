import { Pressable, View } from "react-native";
import { useTheme } from "../theme";
import { T } from "./Text";

/** A row of choices, one selected (the web's `.seg` and the chart's range buttons). Radio semantics. */
export function Segmented<K extends string>({ label, items, value, onChange }: { label: string; items: [K, string][]; value: K; onChange: (k: K) => void }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={{ flexDirection: "row", gap: t.space[1], backgroundColor: t.c.surface2, borderRadius: t.radius.pill, padding: 2, alignSelf: "flex-start" }}>
      {items.map(([k, text]) => (
        <Pressable key={k} accessibilityRole="radio" accessibilityState={{ selected: value === k }} accessibilityLabel={text} onPress={() => onChange(k)}
          hitSlop={6} style={{ minHeight: 36, minWidth: 44, paddingHorizontal: t.space[3], borderRadius: t.radius.pill, justifyContent: "center", alignItems: "center",
            backgroundColor: value === k ? t.c.surface : "transparent" }}>
          <T size="sm" weight={value === k ? "600" : "400"} tone={value === k ? "text" : "text2"}>{text}</T>
        </Pressable>
      ))}
    </View>
  );
}
