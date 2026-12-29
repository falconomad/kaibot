// The run switcher's sheet, "Your paper runs" (the web's profiles/RunMenu.tsx): the main run and the side runs in two groups,
// what they are said once over each; a row has the profile's picture, its badges and its newest change with the day it is of, and the run on screen says
// "Shown". A reader hears on each side run that it is simulated. Then "Add a profile".
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { View, useWindowDimensions } from "react-native";
import type { Book, SeriesPoint } from "@kaibot/shared/book";
import { dateWord, signedMoney } from "@kaibot/shared/fmt";
import type { Marks } from "@kaibot/shared/marks";
import { KIND_ICON } from "@kaibot/shared/profiles/colour";
import { ILL } from "@kaibot/shared/profiles/ill";
import { PK, profilesRpc } from "@kaibot/shared/profiles/rpc";
import { chipLine, kindChip, runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { SIDE_HEAD, SIDE_OVER, firstNumbers, pctWords, sideEnd, sideLive, sideQuiet, sideWords, sidesEnded, sidesUnread, SIDES_UNREAD, useSideRuns } from "@kaibot/shared/profiles/side";
import type { ProfileKind, SideRun } from "@kaibot/shared/profiles/types";
import { type RunDay, runDay } from "@kaibot/shared/runday";
import type { Overview, Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListRow } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { Pill } from "../ui/Pill";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { Picture } from "../ui/Tile";
import { RunBadge } from "./RunBadges";

export interface RunMenuProps { open: boolean; onClose: () => void; run: Run; runs: Run[]; pickRun?: (id: number) => void; overview?: Overview }
const LIVE = new Set(["scheduled", "running", "paused", "halted"]);

/** A profile's name in its hue, with its sign. */
export function ProfileChip({ kind, label }: { kind: ProfileKind; label: string }) {
  const t = useTheme(), k = t.profile(kind);
  return <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: t.space[1], minHeight: 28, borderRadius: t.radius.pill, borderWidth: 1, borderColor: k.line, backgroundColor: k.tint, paddingHorizontal: t.space[2] }}><Icon d={KIND_ICON[kind]} size={13} color={k.hue} /><T size="cap" weight="600" style={{ color: k.hue }}>{label}</T></View>;
}
const Head = ({ children }: { children: string }) => <T size="cap" weight="600" tone="text2" accessibilityRole="header" style={{ marginHorizontal: 2, marginBottom: -6 }}>{children}</T>;

export function RunMenu({ open, onClose, run, runs, pickRun, overview }: RunMenuProps) {
  const qc = useQueryClient(); // what the frame and Home have read already; nothing is asked for here
  const change = runDay(run, overview, qc.getQueryData<Book | null>(["book", run.id]), qc.getQueryData<SeriesPoint[] | null>(["equity_series", run.id]), qc.getQueryData<Marks | null>(["marks"]));
  const t = useTheme(), router = useRouter(), cur = runFacts(run, useRunProfile(run.id).data);
  const list = runs.filter((r) => r.kind === "paper" && (LIVE.has(r.status) || r.id === run.id));
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 }), live = sideLive(caps.data);
  const sideQ = useSideRuns(caps.data), sides = sideQ.data, active = (sides ?? []).filter((r) => r.status === "active"), over = sidesEnded(sides);
  const go = (to: string) => { onClose(); router.push(to as never); };
  return (
    <Sheet open={open} onClose={onClose} title="Your paper runs" testID="run-menu">
      <Head>Main run · trades on the Alpaca paper account</Head>
      <ListCard label="Main run">{list.map((r) => <MainRow key={r.id} r={r} on={r.id === run.id} change={change} pick={() => { pickRun?.(r.id); /* the one on the screen too: Safety may show another run than the other pages */ onClose(); }} />)}</ListCard>
      {active.length > 0 && <><Head>{`Side runs · ${SIDE_HEAD}`}</Head>
        <ListCard label="Side runs">{active.map((r) => <SideRow key={r.id} r={r} open={() => go(`/side/${r.id}`)} />)}</ListCard></>}
      {over.length > 0 && <><Head>{SIDE_OVER}</Head>
        <ListCard label={SIDE_OVER}>{over.map((r) => <SideRow key={r.id} r={r} open={() => go(`/side/${r.id}`)} />)}</ListCard></>}
      {sidesUnread(caps, sideQ) ? <T size="sm" tone="text2">{SIDES_UNREAD}</T> : !live && <T size="sm" tone="text2">{sideQuiet(active.length, over.length)}</T>}
      <View style={{ gap: t.space[2] }}>
        <Button full primary label="Add a profile" icon={<Icon d="plus" size={18} color={t.c.onMain} />} onPress={() => go("/start")} />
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
function MainRow({ r, on, change, pick }: { r: Run; on: boolean; change: RunDay | null; pick: () => void }) {
  const t = useTheme(), f = runFacts(r, useRunProfile(r.id).data), name = r.label ?? `Run ${r.id}`, today = on ? change : null, words = chipLine(f.chip, LIVE.has(r.status) ? null : r.status);
  const tight = useTight(name), end = on ? <>{today !== null && <Pill v={today.usd} size="cap">{`${signedMoney(today.usd)} ${today.label}`}</Pill>}<View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><Icon d="check" size={14} stroke={2.4} color={t.c.accentText} /><T size="cap" weight="600" tone="accent">Shown</T></View></> : null;
  return <ListRow onAct={pick} selected={on} lead={<Lead kind={f.kind} />} title={name} sub={<><Under words={words} nets={f.netsOff.length} filter={f.filterOff} />{tight && end && <Below>{end}</Below>}</>}
    label={`${name}, ${words ? `${words}, ` : ""}main run${on ? ", shown" : ""}${f.netsOff.length ? `, ${f.netsOff.length} safety nets off` : ""}${f.filterOff ? ", market filter off" : ""}${today !== null ? `, ${signedMoney(today.usd)} ${today.label}` : ""}`}
    end={!tight && end ? <End>{end}</End> : undefined} />;
}
/** One that is over says why and when, and its whole change (R8-APP-4). */
export function SideRow({ r, open }: { r: SideRun; open: () => void }) {
  const over = sideEnd(r), change = over ? r.total_change_pct : r.day_change_pct, pc = pctWords(change), day = pc && r.last_session ? `${pc} ${over ? "in all" : `on ${dateWord(r.last_session)}`}` : null, chip = kindChip(r.profile.kind, r.level), tight = useTight(r.profile.name);
  const end = r.last_session === null ? <T size="cap" tone="text2" style={tight ? undefined : { textAlign: "right", maxWidth: 110 }}>{firstNumbers(r)}</T> : day ? <Pill v={(change ?? 0) >= 0 ? 1 : -1} size="cap">{day}</Pill> : null;
  return <ListRow onAct={open} lead={<Lead kind={r.profile.kind} />} title={r.profile.name} sub={<><Under words={chip} nets={r.nets_off.length} filter={r.market_filter_off} />{over && <T size="cap" tone="text2">{over}</T>}{tight && end && <Below>{end}</Below>}</>}
    label={`${r.profile.name}, ${chip}. ${sideWords(r)}${over ? `. ${over}` : ""}${r.nets_off.length ? `. ${r.nets_off.length} safety nets off` : ""}${r.market_filter_off ? ". Market filter off" : ""}${r.last_session === null ? `. ${firstNumbers(r)}` : day ? `. ${day}` : ""}`}
    end={!tight && end ? <End>{end}</End> : undefined} />;
}
