import type { ReactNode } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { VIEW_ICON } from "@kaibot/shared/rulesview";
import { Icon } from "../ui/Icon";
import { T } from "../ui/Text";

/** A warning in a box (the web's `.startover-warn` and `.banner.warn`). */
export function NoteBox({ tone, children }: { tone: "loss" | "warn"; children: ReactNode }) {
  const t = useTheme(), [bg, line] = tone === "loss" ? [t.c.lossTint, t.c.lossLine] : [t.c.warnTint, t.c.warnLine];
  return <View accessible style={{ flexDirection: "row", gap: t.space[3], padding: t.space[3], borderRadius: t.radius.row, borderWidth: 1, borderColor: line, backgroundColor: bg }}><View style={{ marginTop: 2 }}><Icon d={VIEW_ICON.warn} size={18} color={tone === "loss" ? t.c.loss : t.c.warnText} /></View><T size="sm" style={{ flex: 1 }}>{children}</T></View>;
}
