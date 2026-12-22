import { View } from "react-native";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";

/** A check box or a radio button with its words, 44 high; the whole line is the target. */
export function Check({ label, checked, onChange, disabled, radio = false }: { label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; radio?: boolean }) {
  const t = useTheme();
  return (
    <Press onPress={() => onChange(!checked)} disabled={disabled} scale={0.99} accessibilityRole={radio ? "radio" : "checkbox"} accessibilityLabel={label} accessibilityState={{ checked, disabled: !!disabled }} style={{ flexDirection: "row", gap: t.space[3], alignItems: "center", minHeight: t.size.tap }}>
      <View style={{ width: 24, height: 24, borderRadius: radio ? 12 : t.radius.tag, borderWidth: 2, borderColor: checked ? t.c.accent : t.c.control, backgroundColor: checked ? t.c.accent : "transparent", alignItems: "center", justifyContent: "center" }}>{checked && <Icon d="check" size={16} stroke={3} color={t.c.onSea} />}</View>
      <T size="sm" style={{ flex: 1 }}>{label}</T>
    </Press>
  );
}
