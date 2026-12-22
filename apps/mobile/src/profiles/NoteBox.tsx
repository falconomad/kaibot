import type { ReactNode } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { T } from "../ui/Text";

/** A warning in a box (the web's `.startover-warn` and `.banner.warn`). */
export function NoteBox({ tone, children }: { tone: "loss" | "warn"; children: ReactNode }) {
  const t = useTheme(), [bg, line] = tone === "loss" ? [t.c.lossTint, t.c.lossLine] : [t.c.warnTint, t.c.warnLine];
  return <View accessible style={{ padding: t.space[3], borderRadius: t.radius.input, borderWidth: 1, borderColor: line, backgroundColor: bg }}><T size="sm">{children}</T></View>;
}
