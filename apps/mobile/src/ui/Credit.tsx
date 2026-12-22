import { Linking, View } from "react-native";
import { CREDIT_URL } from "@kaibot/shared/logos";
import { useTheme } from "../theme";
import { Press } from "./Press";
import { T } from "./Text";
/** The foot of a page that shows company logos: their licence asks for this visible link on every such page. */
export function Credit() {
  const t = useTheme();
  return (
    <View style={{ alignItems: "center" }}>
      <Press accessibilityRole="link" accessibilityLabel="Logos by AllInvestView. Opens in the browser" onPress={() => { void Linking.openURL(CREDIT_URL); }} style={{ minHeight: t.size.tap, justifyContent: "center" }}>
        <T size="cap" tone="text3">Logos by <T size="cap" tone="text3" style={{ textDecorationLine: "underline" }}>AllInvestView</T></T></Press>
    </View>
  );
}
