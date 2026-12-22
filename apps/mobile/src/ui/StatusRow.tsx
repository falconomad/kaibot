import type { ReactNode } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";

/** One status in a row that opens its explanation (the web's `.status-row`). `exp`: the experiment's dashed lab note. */
export function StatusRow({ tone = "info", children, sub, onPress }: { tone?: "breach" | "warn" | "info" | "exp" | "neutral"; children: ReactNode; sub?: string; onPress?: () => void }) {
  const t = useTheme();
  const [bg, line] = { breach: [t.c.lossTint, t.c.lossLine], warn: [t.c.warnTint, t.c.warnLine], info: [t.c.surface2, t.c.lineStrong], exp: [t.c.expBg, t.c.expLine], neutral: [t.c.surface, t.c.line] }[tone];
  const inside = (
    <>
      {tone === "breach" && <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.down }} />}
      {tone === "exp" && <Icon d="flask" size={16} color={t.c.expText} />}
      <View style={{ flex: 1 }}>{typeof children === "string" ? <T weight="500">{children}</T> : children}{sub ? <T size="sm" tone="text2">{sub}</T> : null}</View>
      {onPress && <Icon d="chevron" size={18} />}
    </>
  );
  const box = { flexDirection: "row" as const, alignItems: "center" as const, gap: t.space[3], minHeight: 56, paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: line, borderStyle: tone === "exp" ? "dashed" as const : "solid" as const, backgroundColor: bg };
  return onPress ? <Press scale={0.98} onPress={onPress} accessibilityHint="Opens the explanation" style={box}>{inside}</Press> : <View accessible style={box}>{inside}</View>;
}
