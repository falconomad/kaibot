// A rule's way as three or four round marks on one line (the web's components/PathMarks.tsx): Draft, Tested, Result, On paper.
// A tap opens the same steps in full words. The words and `said` carry the state; colour and sign repeat it.
import { View } from "react-native";
import { type PathMark, VIEW_ICON } from "@kaibot/shared/rulesview";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";

export function PathMarks({ marks, onPress, label }: { marks: PathMark[]; onPress?: () => void; label: string }) {
  const t = useTheme(), words = `${label}: ${marks.map((m) => m.said ?? [m.title, m.note].filter(Boolean).join(", ")).join(". ")}`;
  const box = { flexDirection: "row" as const, paddingTop: t.space[4], paddingBottom: t.space[3], paddingHorizontal: t.space[1], backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: 20 };
  const inside = marks.map((m, i) => { const k = t.tone(m.tone); return (
    <View key={m.title} style={{ flex: 1, minWidth: 0, alignItems: "center" }}>
      {i > 0 && <View style={{ position: "absolute", top: 17, right: "50%", width: "100%", height: 2, paddingHorizontal: 24 }}><View style={{ flex: 1, borderRadius: 1, backgroundColor: t.c.lineStrong }} /></View>}
      <View style={{ width: 36, height: 36, borderRadius: 18, marginBottom: t.space[2], borderWidth: 1, borderColor: k.l, backgroundColor: k.t, alignItems: "center", justifyContent: "center" }}><Icon d={VIEW_ICON[m.icon]} size={18} stroke={2.4} color={k.c} /></View>
      <T size="cap" weight="600" style={{ textAlign: "center" }}>{m.title}</T>{m.note && <T size="cap" tone="text2" style={{ textAlign: "center" }}>{m.note}</T>}
    </View>); });
  return onPress ? <Press scale={0.985} onPress={onPress} accessibilityLabel={words} accessibilityHint="Opens the details" style={box}>{inside}</Press> : <View accessible accessibilityLabel={words} style={box}>{inside}</View>;
}
