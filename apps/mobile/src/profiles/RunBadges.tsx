// "Safety nets off · N" and "Market filter off" under a page's title (the web's profiles/RunBadges.tsx, NetsOffSheet.tsx):
// only when the server reports them; the nets badge opens the list, each net with what it risks and since when.
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { clock, dateWord } from "@kaibot/shared/fmt";
import { type BadgeKind, badgeText } from "@kaibot/shared/profiles/badgewords";
import { profilesRpc } from "@kaibot/shared/profiles/rpc";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { netsOffNames, rowOf } from "@kaibot/shared/safetynets";
import type { Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";

const SHIELD_OFF = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z M4 4 L20 20";
export function RunBadge({ kind, count = 0, onOpen, children }: { kind: BadgeKind; count?: number; onOpen?: () => void; children?: string }) {
  const t = useTheme(), body = <Tag tone={kind === "side" ? "grey" : "amber"} icon={kind === "side" ? undefined : <Icon d={SHIELD_OFF} size={14} color={t.c.warnText} />}>{children ?? badgeText(kind, count)}</Tag>;
  return onOpen ? <Press onPress={onOpen} accessibilityLabel={badgeText(kind, count)} accessibilityHint="Opens the list" style={{ minHeight: t.size.tap, justifyContent: "center" }}>{body}</Press> : body;
}
export function RunBadges({ run }: { run: Run }) {
  const t = useTheme(), f = runFacts(run, useRunProfile(run.kind === "paper" ? run.id : null).data), [open, setOpen] = useState(false);
  if (!f.netsOff.length && !f.filterOff) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[2] }}>
      {f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} onOpen={() => setOpen(true)} />}
      {f.filterOff && !f.netsOff.includes("market_filter") && <RunBadge kind="filter" />}
      {f.netsOff.length > 0 && <NetsOffSheet open={open} onClose={() => setOpen(false)} run={run} keys={f.netsOff} profileId={f.profileId} editable={f.kind === "custom"} />}
    </View>
  );
}
function NetsOffSheet({ open, onClose, run, keys, profileId, editable }: { open: boolean; onClose: () => void; run: Run; keys: string[]; profileId: number | null; editable: boolean }) {
  const router = useRouter(), t = useTheme();
  const ev = useQuery({ queryKey: ["profileEvents", profileId], queryFn: () => profilesRpc.events(profileId!), enabled: open && !!profileId, retry: false });
  const since = (k: string) => (ev.data ?? []).find((e) => e.type === "safety_net_off" && e.detail?.key === k)?.at ?? null, names = netsOffNames(keys);
  return (
    <Sheet open={open} onClose={onClose} title={`Safety nets off on ${run.label ?? `Run ${run.id}`}`}
      footer={editable && profileId ? <Button full primary label="Edit settings" onPress={() => { onClose(); router.push(`/profiles/custom/${profileId}`); }} /> : undefined}>
      {keys.map((k, i) => { const r = rowOf(k), at = since(k); return (
        <View key={k} accessible style={{ gap: 2, paddingBottom: t.space[2] }}><T weight="600">{`${r?.name ?? names[i] ?? "Another setting"}${at ? ` · off since ${dateWord(at)} ${clock(at)}` : ""}`}</T>{r?.risk ? <T size="sm" tone="text2">{r.risk}</T> : null}</View>); })}
      <T size="cap" tone="text2">{`Every change is logged. Your Stop and sell button always works, and ${NAME}'s integrity checks stay on.`}</T>
    </Sheet>
  );
}
