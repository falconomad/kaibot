// The run switcher's sheet, "Your paper runs" (the web's profiles/RunMenu.tsx): the main run and the side runs in two groups,
// what they are said once over each; a row has the profile's picture, its badges and today's change, and the run on screen says
// "Shown". A reader hears on each side run that it is simulated. Then "Add a profile".
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { View, useWindowDimensions } from "react-native";
import { signedMoney } from "@kaibot/shared/fmt";
import { KIND_ICON } from "@kaibot/shared/profiles/colour";
import { ILL } from "@kaibot/shared/profiles/ill";
import { PK, profilesRpc } from "@kaibot/shared/profiles/rpc";
import { kindChip, runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { SIDE_HEAD, pctWords, sideLive, sideWords, useSideRuns } from "@kaibot/shared/profiles/side";
import type { ProfileKind, SideRun } from "@kaibot/shared/profiles/types";
import type { Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListRow } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { Pill } from "../ui/Pill";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { Picture } from "../ui/Tile";
import { RunBadge } from "./RunBadges";

export interface RunMenuProps { open: boolean; onClose: () => void; run: Run; runs: Run[]; pickRun?: (id: number) => void; todayPnl: number | null }
const LIVE = new Set(["scheduled", "running", "paused", "halted"]);

/** A profile's name in its hue, with its sign. */
export function ProfileChip({ kind, label }: { kind: ProfileKind; label: string }) {
  const t = useTheme(), k = t.profile(kind);
  return <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: t.space[1], minHeight: 28, borderRadius: t.radius.pill, borderWidth: 1, borderColor: k.line, backgroundColor: k.tint, paddingHorizontal: t.space[2] }}><Icon d={KIND_ICON[kind]} size={13} color={k.hue} /><T size="cap" weight="600" style={{ color: k.hue }}>{label}</T></View>;
}
const Head = ({ children }: { children: string }) => <T size="cap" weight="600" tone="text2" accessibilityRole="header" style={{ marginHorizontal: 2, marginBottom: -6 }}>{children}</T>;

export function RunMenu({ open, onClose, run, runs, pickRun, todayPnl }: RunMenuProps) {
  const t = useTheme(), router = useRouter(), cur = runFacts(run, useRunProfile(run.id).data);
  const list = runs.filter((r) => r.kind === "paper" && (LIVE.has(r.status) || r.id === run.id));
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 }), live = sideLive(caps.data);
  const active = (useSideRuns(caps.data).data ?? []).filter((r) => r.status === "active");
  const go = (to: string) => { onClose(); router.push(to as never); };
  return (
    <Sheet open={open} onClose={onClose} title="Your paper runs" testID="run-menu">
      <Head>Main run · trades on the Alpaca paper account</Head>
      <ListCard label="Main run">{list.map((r) => <MainRow key={r.id} r={r} on={r.id === run.id} todayPnl={todayPnl} pick={() => { if (r.id !== run.id) pickRun?.(r.id); onClose(); }} />)}</ListCard>
      {active.length > 0 && <><Head>{`Side runs · ${SIDE_HEAD}`}</Head>
        <ListCard label="Side runs">{active.map((r) => <SideRow key={r.id} r={r} open={() => go(`/side/${r.id}`)} />)}</ListCard></>}
      {!live && <T size="sm" tone="text2">{active.length ? "The evening simulation has not run for a week. These side runs keep their last figures until it runs again." : "Side runs, simulated each evening next to your main run: coming soon."}</T>}
      <View style={{ gap: t.space[2] }}>
        <Button full primary label="+ Add a profile" onPress={() => go("/start")} />
        {cur.kind === "custom" && cur.profileId ? <Button full label={`Edit settings of ${run.label ?? `Run ${run.id}`}`} onPress={() => go(`/profiles/custom/${cur.profileId}`)} /> : null}
      </View>
    </Sheet>
  );
}
function Lead({ kind }: { kind: ProfileKind }) { return <Picture shapes={ILL[kind]} hue={useTheme().profile(kind).hue} size={44} />; }
function Under({ words, nets, filter }: { words: string; nets: number; filter: boolean }) {
  const t = useTheme();
  return <View style={{ gap: t.space[1] }}><T size="cap" tone="text2">{words}</T>{(nets > 0 || filter) && <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[1] }}>{nets > 0 && <RunBadge kind="nets" count={nets} />}{filter && <RunBadge kind="filter" />}</View>}</View>;
}
const End = ({ children }: { children: ReactNode }) => <View style={{ alignItems: "flex-end", gap: 4, flexShrink: 0 }}>{children}</View>;
/** A long name or larger text: the row's figures stand under the name, so that no word is broken to make room for them. */
const useTight = (name: string) => useWindowDimensions().fontScale > 1.1 || name.length > 14;
const Below = ({ children }: { children: ReactNode }) => <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 4 }}>{children}</View>;
function MainRow({ r, on, todayPnl, pick }: { r: Run; on: boolean; todayPnl: number | null; pick: () => void }) {
  const t = useTheme(), f = runFacts(r, useRunProfile(r.id).data), name = r.label ?? `Run ${r.id}`, today = on && todayPnl !== null ? todayPnl : null, words = `${f.chip}${LIVE.has(r.status) ? "" : ` · ${r.status}`}`;
  const tight = useTight(name), end = on ? <>{today !== null && <Pill v={today} size="cap">{`${signedMoney(today)} today`}</Pill>}<View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><Icon d="check" size={14} stroke={2.4} color={t.c.accentText} /><T size="cap" weight="600" tone="accent">Shown</T></View></> : null;
  return <ListRow onAct={pick} selected={on} lead={<Lead kind={f.kind} />} title={name} sub={<><Under words={words} nets={f.netsOff.length} filter={f.filterOff} />{tight && end && <Below>{end}</Below>}</>}
    label={`${name}, ${words}, main run${on ? ", shown" : ""}${f.netsOff.length ? `, ${f.netsOff.length} safety nets off` : ""}${f.filterOff ? ", market filter off" : ""}${today !== null ? `, ${signedMoney(today)} today` : ""}`}
    end={!tight && end ? <End>{end}</End> : undefined} />;
}
function SideRow({ r, open }: { r: SideRun; open: () => void }) {
  const day = pctWords(r.day_change_pct), chip = kindChip(r.profile.kind, r.level), tight = useTight(r.profile.name);
  const end = r.last_session === null ? <T size="cap" tone="text2" style={tight ? undefined : { textAlign: "right", maxWidth: 110 }}>First numbers after tonight</T> : day ? <Pill v={(r.day_change_pct ?? 0) >= 0 ? 1 : -1} size="cap">{`${day} today`}</Pill> : null;
  return <ListRow onAct={open} lead={<Lead kind={r.profile.kind} />} title={r.profile.name} sub={<><Under words={chip} nets={r.nets_off.length} filter={r.market_filter_off} />{tight && end && <Below>{end}</Below>}</>}
    label={`${r.profile.name}, ${chip}. ${sideWords(r)}${r.nets_off.length ? `. ${r.nets_off.length} safety nets off` : ""}${r.market_filter_off ? ". Market filter off" : ""}${r.last_session === null ? ". First numbers after tonight" : day ? `. ${day} today` : ""}`}
    end={!tight && end ? <End>{end}</End> : undefined} />;
}
