// The Rules tab's head (the web's RulesHead): its name, and Rules · Lists over the whole width.
import { router } from "expo-router";
import { View } from "react-native";
import { useTheme } from "../theme";
import { Segmented } from "../ui/Segmented";
import { T } from "../ui/Text";
import { LISTS, RULES } from "./nav";

export function RulesHead({ at }: { at: "rules" | "lists" }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[4] }}>
      <T size="xl" accessibilityRole="header">Rules</T>
      <Segmented tabs pages full label="Rules and lists" items={[["rules", "Rules"], ["lists", "Lists"]] as const} value={at} onChange={(k) => router.navigate((k === "rules" ? RULES : LISTS) as never)} />
    </View>
  );
}
