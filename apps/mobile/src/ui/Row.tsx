import type { ReactNode } from "react";
import { Children, Fragment, isValidElement } from "react";
import { type StyleProp, View, type ViewStyle, useWindowDimensions } from "react-native";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";
import { flat } from "./platform";

/** A list in a card, a hairline between its rows (the web's `.rows`). */
export function Rows({ children, label, style }: { children: ReactNode; label?: string; style?: StyleProp<ViewStyle> }) {
  const t = useTheme(), items = Children.toArray(children).filter(isValidElement);
  return (
    <View accessibilityRole="list" accessibilityLabel={label} style={[flat, { borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface, overflow: "hidden" }, style]}>
      {items.map((c, i) => <Fragment key={c.key ?? i}>{i > 0 && <View style={{ height: 1, backgroundColor: t.c.line }} />}{c}</Fragment>)}
    </View>
  );
}
interface RowProps { /** the tile or icon at the left */ start?: ReactNode; title: ReactNode; /** one muted line, or what goes under the title */ sub?: ReactNode; /** the figure at the right */ end?: ReactNode;
  onPress?: () => void; chevron?: boolean; accessibilityLabel?: string; accessibilityHint?: string; testID?: string; disabled?: boolean }
/** One row: at least 64 high, 16 at the sides, as on the web. Always plain: colour is for its tile and its figures. */
export function Row({ start, title, sub, end, onPress, chevron = false, testID, disabled, ...a11y }: RowProps) {
  const t = useTheme(), small = useWindowDimensions().width <= 360; // the web's rows on the smallest phones
  const body = (
    <>
      {start}
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        {typeof title === "string" ? <T weight="600">{title}</T> : title}
        {typeof sub === "string" ? <T size="sm" tone="text2">{sub}</T> : sub}
      </View>
      {end !== undefined && <View style={{ alignItems: "flex-end", gap: 2, flexShrink: 0 }}>{typeof end === "string" ? <T weight="600">{end}</T> : end}</View>}
      {chevron && <Icon d="chevron" size={18} color={t.c.text3} />}
    </>
  );
  const box: ViewStyle = { flexDirection: "row", alignItems: "center", gap: t.space[small ? 2 : 4], minHeight: t.size.row, paddingVertical: t.space[3], paddingHorizontal: t.space[small ? 3 : 4], overflow: "hidden" };
  return onPress ? <Press scale={0.99} onPress={onPress} disabled={disabled} style={box} testID={testID} {...a11y}>{body}</Press>
    : <View accessible={!!a11y.accessibilityLabel} style={box} testID={testID} {...a11y}>{body}</View>;
}
