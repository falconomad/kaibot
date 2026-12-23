import type { ReactNode } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";
import { buzz } from "./platform";

/** A tick box with its sentence; the whole row is the target. `radio`: one of a few answers. */
export function TickLine({ on, onChange, children, disabled, radio = false }: { on: boolean; onChange: (v: boolean) => void; children: string; disabled?: boolean; radio?: boolean }) {
  const t = useTheme();
  return (
    <Press scale={0.99} accessibilityRole={radio ? "radio" : "checkbox"} accessibilityState={{ checked: on, disabled: !!disabled }} accessibilityLabel={children} disabled={disabled} onPress={() => { buzz("toggle"); onChange(!on); }}
      style={{ flexDirection: "row", gap: t.space[3], minHeight: t.size.tap, alignItems: "flex-start", paddingVertical: t.space[1] }}>
      <View style={{ width: 22, height: 22, borderRadius: radio ? 11 : 6, borderWidth: 2, borderColor: on ? t.c.text : t.c.control, backgroundColor: on ? t.c.text : "transparent", alignItems: "center", justifyContent: "center" }}>{on && <Icon d="check" size={14} color={t.c.bg} stroke={3} />}</View>
      <T size="sm" style={{ flex: 1 }}>{children}</T>
    </Press>
  );
}
/** The round tick of a picked card; `children`: its place instead of the tick. */
export function Tick({ on, colour, children }: { on: boolean; colour?: string; children?: ReactNode }) {
  const t = useTheme(), c = colour ?? t.c.text;
  return (
    <View style={{ width: 24, height: 24, borderRadius: 12, borderWidth: 2, borderColor: on ? c : t.c.control, backgroundColor: on ? c : "transparent", alignItems: "center", justifyContent: "center" }}>
      {on && (children !== undefined ? <T size="cap" weight="700" maxFontSizeMultiplier={1} style={{ color: t.c.bg, lineHeight: 17 }}>{children}</T> : <Icon d="check" size={13} color={t.c.bg} stroke={3.5} />)}
    </View>
  );
}
