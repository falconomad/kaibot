// The web's small tables on a phone: the first column takes the room it needs, the others stand at the right. A row is
// read as one: "Sector Technology, Share of pot 31.2%".
import { ScrollView, View } from "react-native";
import { useTheme } from "../theme";
import { type TextTone, T } from "./Text";

/** `widths`: a column's share of the width (the first is wider). `min`: scrolls sideways when the phone is narrower. */
export function Table({ head, rows, label, widths, min = 0, tones, left = 1 }: { head: string[]; rows: string[][]; label: string; widths?: number[]; min?: number; /** one cell's tone */ tones?: (row: number, col: number) => TextTone | undefined; /** how many columns stand at the left */ left?: number }) {
  const t = useTheme(), flex = (i: number) => ({ flex: widths?.[i] ?? (i ? 1 : 1.4) }), end = (i: number) => (i < left ? "left" as const : "right" as const);
  const body = (
    <View accessibilityLabel={label} style={{ flex: 1, minWidth: min }}>
      <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", gap: t.space[3], paddingBottom: t.space[2] }}>{head.map((h, i) => <View key={h} style={flex(i)}><T size="cap" weight="600" tone="text2" style={{ textAlign: end(i) }}>{h}</T></View>)}</View>
      {rows.map((r, n) => (
        <View key={n} accessible accessibilityLabel={r.map((c, i) => `${head[i]} ${c}`).join(", ")} style={{ flexDirection: "row", gap: t.space[3], paddingVertical: t.space[2], borderTopWidth: 1, borderTopColor: t.c.line }}>
          {r.map((c, i) => <View key={i} style={flex(i)}><T size="sm" tone={tones?.(n, i) ?? "text"} style={{ textAlign: end(i) }}>{c}</T></View>)}
        </View>
      ))}
    </View>
  );
  return min ? <ScrollView horizontal contentContainerStyle={{ flexGrow: 1 }} showsHorizontalScrollIndicator>{body}</ScrollView> : body;
}
