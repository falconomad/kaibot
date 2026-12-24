// Every setting and safety net in words (the web's profiles/NetRows.tsx): the kaibo default sheet and "everything else"
// of Guided and Flexible. One plain card per group, its hue on the chip and the title; a net says "On · locked", the owner's own setting "yours to set".
import type { ReactNode } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { GROUP_ICON } from "@kaibot/shared/profiles/groupicons";
import { ALWAYS_ON, GROUPS, type GroupId } from "@kaibot/shared/safetynets";
import type { Level } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Card } from "../ui/Card";
import { Icon } from "../ui/Icon";
import { T } from "../ui/Text";
import { IconChip } from "../ui/Tile";
import { groupColours } from "./group";

export const LOCK = "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11";
export function GroupCard({ g, icon, title, children }: { g: GroupId | "off"; icon: string; title: string; children: ReactNode }) {
  const t = useTheme(), k = groupColours(t, g);
  return (
    <Card style={{ borderRadius: t.radius.row, paddingVertical: t.space[3] }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><IconChip icon={icon} size="s" colors={{ c: k.hue, l: k.line, t: k.tint }} tinted /><T size="sm" weight="600" accessibilityRole="header" style={{ color: k.hue, flex: 1 }}>{title}</T></View>
      {children}
    </Card>
  );
}
export function NetTag({ g, lock = false, grey = false, children }: { g: GroupId; lock?: boolean; grey?: boolean; children: string }) {
  const t = useTheme(), k = groupColours(t, g), ink = grey ? t.c.slate : k.hue;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: t.space[1], marginTop: t.space[1], paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.tag, borderWidth: 1, borderColor: grey ? t.c.lineStrong : k.line, backgroundColor: grey ? t.c.surface2 : `${t.c.paper}80` }}>
      {lock && <Icon d={LOCK} size={12} color={ink} />}<T size="cap" weight="600" style={{ color: ink, flexShrink: 1 }}>{children}</T>
    </View>
  );
}
export function NetRows({ level, yours = [], off = [] }: { level: Level; yours?: string[]; off?: string[] }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[3] }}>
      {GROUPS.map((g) => (
        <GroupCard key={g.id} g={g.id} icon={GROUP_ICON[g.id]} title={g.title}>
          <View>{g.rows.map((r) => (
            <View key={r.key} accessible style={{ borderTopWidth: 1, borderTopColor: t.c.line, paddingVertical: t.space[3], gap: 2 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[3] }}><T size="sm" weight="600" style={{ flex: 1 }}>{r.name}</T><T size="sm" weight="600" style={{ textAlign: "right", flexShrink: 1, maxWidth: "55%" }}>{off.includes(r.key) ? "off" : r.value(level)}</T></View>
              <T size="cap" tone="text2">{off.includes(r.key) ? r.offSentence ?? r.sentence : r.sentence}</T>
              {yours.includes(r.key) ? <NetTag g={g.id}>yours to set</NetTag> : r.unused ? <NetTag g={g.id} grey>{r.unused}</NetTag> : g.id === "nets" ? <NetTag g="nets" lock>On · locked</NetTag> : null}
            </View>
          ))}</View>
        </GroupCard>
      ))}
      <GroupCard g="nets" icon={LOCK} title="Always on">
        <T size="cap" tone="text2">{`These keep ${NAME} honest. No profile can switch them off, Custom included.`}</T>
        {ALWAYS_ON.map((a) => <View key={a} style={{ flexDirection: "row", gap: t.space[2] }}><View style={{ marginTop: 4 }}><Icon d={LOCK} size={12} color={t.c.gain} /></View><T size="sm" style={{ flex: 1 }}>{a}</T></View>)}
      </GroupCard>
    </View>
  );
}
