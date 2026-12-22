// "Safety nets off · N" and "Market filter off", where the run shows. STUB for frontend B: the nets badge opens the list
// of nets that are off (the web's NetsOffSheet); until then it opens Safety.
import { router } from "expo-router";
import { View } from "react-native";
import { badgeText } from "@kaibot/shared/profiles/badgewords";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import type { Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Icon } from "../ui/Icon";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";

const OFF = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z M4 4 L20 20";
export function RunBadges({ run }: { run: Run }) {
  const t = useTheme(), f = runFacts(run, useRunProfile(run.kind === "paper" ? run.id : null).data), icon = <Icon d={OFF} size={14} color={t.c.warnText} />;
  if (!f.netsOff.length && !f.filterOff) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
      {f.netsOff.length > 0 && <Press onPress={() => router.navigate("/safety")} accessibilityLabel={badgeText("nets", f.netsOff.length)} style={{ minHeight: t.size.tap, justifyContent: "center" }}><Tag tone="amber" icon={icon}>{badgeText("nets", f.netsOff.length)}</Tag></Press>}
      {f.filterOff && !f.netsOff.includes("market_filter") && <View style={{ minHeight: t.size.tap, justifyContent: "center" }}><Tag tone="amber" icon={icon}>{badgeText("filter", 0)}</Tag></View>}
    </View>
  );
}
