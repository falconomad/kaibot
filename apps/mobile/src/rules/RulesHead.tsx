// The Rules tab's head (the web's RulesHead): New rule, Describe an idea, and Rules · Lists.
import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Segmented } from "../ui/Segmented";
import { T } from "../ui/Text";
import { DescribeIdea } from "./DescribeIdea";
import { LISTS, RULES, go } from "./nav";
import { useRulesLibrary } from "./useRulesLibrary";

export function RulesHead({ at }: { at: "rules" | "lists" }) {
  const t = useTheme(), lib = useRulesLibrary(), [describe, setDescribe] = useState(false);
  return (
    <View style={{ gap: t.space[4] }}>
      <T size="xl" accessibilityRole="header">Rules</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        <Button primary label="New rule" icon={<Icon d="plus" size={18} color={t.c.onSea} />} onPress={() => go(`${RULES}/new`)} />
        <Button label="Describe an idea" onPress={() => setDescribe(true)} />
      </View>
      <Segmented tabs pages label="Rules and lists" items={[["rules", "Rules"], ["lists", "Lists"]] as const} value={at} onChange={(k) => router.navigate((k === "rules" ? RULES : LISTS) as never)} />
      <DescribeIdea open={describe} onClose={() => setDescribe(false)} lists={lib.data?.lists ?? []} onDraft={(draft) => go(`${RULES}/new`, { draft })} />
    </View>
  );
}
