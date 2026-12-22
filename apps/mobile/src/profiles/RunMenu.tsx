// The run switcher's sheet, "Your paper runs" (the web's profiles/RunMenu.tsx): the main run and the side runs, each with
// its profile, its badges and today's change; a side run always says it is simulated. Then "Add a profile".
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { signedMoney } from "@kaibot/shared/fmt";
import { PK, profilesRpc } from "@kaibot/shared/profiles/rpc";
import { kindChip, runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { pctWords, sideLive, sideWords, useSideRuns } from "@kaibot/shared/profiles/side";
import type { ProfileKind, SideRun } from "@kaibot/shared/profiles/types";
import type { Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { Figure, T } from "../ui/Text";
import { RunBadge } from "./RunBadges";

export interface RunMenuProps { open: boolean; onClose: () => void; run: Run; runs: Run[]; pickRun?: (id: number) => void; todayPnl: number | null }
const LIVE = new Set(["scheduled", "running", "paused", "halted"]);

/** A profile's name in its hue. */
export function ProfileChip({ kind, label }: { kind: ProfileKind; label: string }) {
  const t = useTheme(), k = t.profile(kind);
  return <View style={{ alignSelf: "flex-start", borderRadius: t.radius.pill, backgroundColor: k.tint, paddingHorizontal: t.space[2], paddingVertical: 2 }}><T size="cap" weight="600" style={{ color: k.hue }}>{label}</T></View>;
}
const Role = ({ children }: { children: string }) => { const t = useTheme(); return <View style={{ alignSelf: "flex-start", borderRadius: t.radius.tag, borderWidth: 1, borderColor: t.c.lineStrong, paddingHorizontal: t.space[2], paddingVertical: 2 }}><T size="cap" weight="600" tone="text2">{children}</T></View>; };

export function RunMenu({ open, onClose, run, runs, pickRun, todayPnl }: RunMenuProps) {
  const t = useTheme(), router = useRouter(), cur = runFacts(run, useRunProfile(run.id).data);
  const list = runs.filter((r) => r.kind === "paper" && (LIVE.has(r.status) || r.id === run.id));
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 }), live = sideLive(caps.data);
  const active = (useSideRuns(caps.data).data ?? []).filter((r) => r.status === "active");
  const go = (to: string) => { onClose(); router.push(to as never); };
  return (
    <Sheet open={open} onClose={onClose} title="Your paper runs" testID="run-menu">
      <T tone="text2">{`One main run trades on the Alpaca paper account. Side runs are simulated each evening with ${NAME}'s paper fill model, never sent to Alpaca.`}</T>
      <View accessibilityLabel="Your paper runs">
        {list.map((r, i) => <MainRow first={!i} key={r.id} r={r} on={r.id === run.id} todayPnl={todayPnl} pick={() => { if (r.id !== run.id) pickRun?.(r.id); onClose(); }} />)}
        {active.map((r) => <SideRow key={`s${r.id}`} r={r} open={() => go(`/side/${r.id}`)} />)}
      </View>
      {!live && <T size="sm" tone="text2">{active.length ? "The evening simulation has not run for a week. These side runs keep their last figures until it runs again." : "Side runs, simulated each evening next to your main run: coming soon."}</T>}
      <View style={{ gap: t.space[2] }}>
        <Button full primary label="+ Add a profile" onPress={() => go("/start")} />
        {cur.kind === "custom" && cur.profileId ? <Button full label={`Edit settings of ${run.label ?? `Run ${run.id}`}`} onPress={() => go(`/profiles/custom/${cur.profileId}`)} /> : null}
      </View>
    </Sheet>
  );
}
function Line({ first = false, main = false, name, on = false, tags, under, end, say, press }: { first?: boolean; main?: boolean; name: string; on?: boolean; tags: ReactNode; under?: string; end?: ReactNode; say: string; press: () => void }) {
  const t = useTheme();
  return (
    <Press onPress={press} scale={0.99} accessibilityLabel={say} accessibilityState={{ selected: on }} style={{ flexDirection: "row", alignItems: "flex-start", gap: t.space[3], minHeight: t.size.row, paddingVertical: t.space[3], paddingHorizontal: t.space[1], borderTopWidth: first ? 0 : 1, borderTopColor: t.c.line }}>
      <View style={{ width: 24, height: 24, borderRadius: 12, borderWidth: on || !main ? 0 : 2, borderColor: t.c.control, backgroundColor: on ? t.c.accent : "transparent", alignItems: "center", justifyContent: "center" }}>{on && <Icon d="check" size={14} stroke={3} color={t.c.onSea} />}</View>
      <View style={{ flex: 1, gap: t.space[1] }}><T size="sm" weight="600">{name}</T><View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2], marginTop: t.space[1] }}>{tags}</View>{under ? <T size="cap" weight="600" tone="text2" style={{ marginTop: t.space[1] }}>{under}</T> : null}</View>
      {end}
    </Press>
  );
}
function MainRow({ first, r, on, todayPnl, pick }: { first: boolean; r: Run; on: boolean; todayPnl: number | null; pick: () => void }) {
  const f = runFacts(r, useRunProfile(r.id).data), name = r.label ?? `Run ${r.id}`, today = on && todayPnl !== null ? todayPnl : null;
  return <Line first={first} main name={name} on={on} press={pick} say={`${name}, ${f.chip}, main run${f.netsOff.length ? `, ${f.netsOff.length} safety nets off` : ""}${today !== null ? `, ${signedMoney(today)} today` : ""}`}
    tags={<><ProfileChip kind={f.kind} label={f.chip} /><Role>Main</Role>{f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} />}{f.filterOff && <RunBadge kind="filter" />}</>}
    end={today !== null ? <Figure v={today} size="cap">{`${signedMoney(today)} today`}</Figure> : undefined} />;
}
function SideRow({ r, open }: { r: SideRun; open: () => void }) {
  const t = useTheme(), day = pctWords(r.day_change_pct), words = sideWords(r);
  return <Line name={r.profile.name} press={open} say={`${r.profile.name}, ${kindChip(r.profile.kind, r.level)}. ${words}${day ? `. ${day} today` : ""}`} under={words}
    tags={<><ProfileChip kind={r.profile.kind} label={kindChip(r.profile.kind, r.level)} /><Role>Side run</Role>{r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}{r.market_filter_off && <RunBadge kind="filter" />}</>}
    end={r.last_session === null ? <T size="cap" tone="text2" style={{ maxWidth: 90, textAlign: "right", marginLeft: t.space[1] }}>First numbers after tonight</T> : day ? <Figure v={r.day_change_pct} size="cap">{`${day} today`}</Figure> : undefined} />;
}
