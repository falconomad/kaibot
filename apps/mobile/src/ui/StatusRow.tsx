import type { ReactNode } from "react";
import { View } from "react-native";
import Svg, { Line } from "react-native-svg";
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
      {tone === "exp" && <Svg width={8} height="200%" style={{ position: "absolute", left: 0, top: 0 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">{Array.from({ length: 40 }, (_, i) => <Line key={i} x1={0} y1={i * 8} x2={8} y2={i * 8 - 8} stroke={t.c.expHatch} strokeWidth={2} />)}</Svg>}
      {tone === "exp" && <Icon d="flask" size={16} color={t.c.expText} />}
      <View style={{ flex: 1 }}>{typeof children === "string" ? <T weight="500">{children}</T> : children}{sub ? <T size="sm" tone="text2">{sub}</T> : null}</View>
      {onPress && <Icon d="chevron" size={18} />}
    </>
  );
  const box = { flexDirection: "row" as const, alignItems: "center" as const, gap: t.space[3], minHeight: 56, paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: line, borderStyle: tone === "exp" ? "dashed" as const : "solid" as const, backgroundColor: bg, overflow: "hidden" as const, ...(tone === "exp" ? { paddingLeft: t.space[6] } : {}) };
  return onPress ? <Press scale={0.98} onPress={onPress} accessibilityHint="Opens the explanation" style={box}>{inside}</Press> : <View accessible style={box}>{inside}</View>;
}
