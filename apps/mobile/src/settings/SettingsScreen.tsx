// Settings (the web's pages/Settings.tsx): four plain lists, the colour in the icons; "Devices and notifications" and
// "Levels" are their own short pages (/settings?s=device), and every group's address opens it alone, with a way back.
import { openPage } from "@/openPage";
import Constants from "expo-constants";
import { router, useLocalSearchParams, useRouter } from "expo-router";
import { useBackCloses } from "../ui/platform";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { levelPlan } from "@kaibot/shared/derive";
import { ILL } from "@kaibot/shared/profiles/ill";
import { chipLine, runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { SIDE_HEAD, SIDES_UNREAD, useSideList } from "@kaibot/shared/profiles/side";
import { ACCOUNT_LINE, DEVICE_ICON, LIVE, MOTION_WORDS, RUNS_WORDS, SECTIONS, type SectionId, THEME_WORDS, levelsView, runSentence, runStateSentence, runTile } from "@kaibot/shared/settingsview";
import type { Run } from "@kaibot/shared/types";
import { useRunCtx } from "../run";
import { useTheme, useThemeChoice } from "../theme";
import { ProfileList } from "../profiles/ProfileList";
import { SideRow } from "../profiles/RunMenu";
import { RunBadge } from "../profiles/RunBadges";
import { Card } from "../ui/Card";
import { KV } from "../ui/KV";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Segmented } from "../ui/Segmented";
import { T } from "../ui/Text";
import { InOrder } from "../ui/InOrder";
import { ListCard, ListRow, Note, SectionHead } from "../ui/Cards";
import { CardHead, Picture } from "../ui/Tile";
import { Toggle } from "../ui/Toggle";
import { SignOutRow } from "./MoreScreen";
import { NotificationsCard } from "./NotificationsCard";
import { PeopleCard } from "./People";
import { TwoFactorCard } from "./TwoFactor";

const isSection = (v: unknown): v is SectionId => SECTIONS.some((x) => x.id === v);

export function SettingsScreen() {
  const { s } = useLocalSearchParams<{ s?: string }>(), section = isSection(s) ? s : null, t = useTheme(), { runs } = useRunCtx();
  // a part of Settings is this page with another address: the way back is the address, the tabs' own history knows only the page before Settings
  const up = () => router.setParams({ s: undefined });
  useBackCloses(section !== null, up);
  if (section) return (
    <Screen key={section} anchor="more" back={{ label: "Settings", onPress: up }} tabs={false} title={SECTIONS.find((x) => x.id === section)!.label}>
      <Section id={section} />
    </Screen>
  );
  const Group = (label: string, children: ReactNode, count?: string) => <View key={label} style={{ gap: t.space[3], marginTop: t.space[1] }}><SectionHead count={count}>{label}</SectionHead>{children}</View>;
  return (
    <Screen anchor="more" title="Settings" back={{ label: "More", to: "/more" }} tabs={false} testID="settings">
      {Group("Appearance", <ListCard><ThemeRow /><MotionRow /><ListRow to="/settings?s=device" icon={DEVICE_ICON} tone="blue" title="Devices and notifications" sub="This app, notifications" /></ListCard>)}
      <InOrder gap={t.space[4]} parts={[
        Group("Runs and profiles", <Runs levels />, `${runs.length} run${runs.length === 1 ? "" : "s"}`),
        Group("People", <PeopleCard />),
        Group("Account", <ListCard><TwoFactorCard /><SignOutRow sub={ACCOUNT_LINE} /></ListCard>),
      ]} />
    </Screen>
  );
}
function Section({ id }: { id: SectionId }): ReactNode {
  switch (id) {
    case "appearance": return <ListCard><ThemeRow /><MotionRow /></ListCard>;
    case "device": return <><NotificationsCard /><ThisApp /></>;
    case "people": return <PeopleCard />;
    case "signin": return <ListCard><TwoFactorCard /></ListCard>;
    case "runs": return <Runs />;
    case "levels": return <Levels />;
  }
}
function ThemeRow() {
  const { choice, setChoice } = useThemeChoice();
  return (
    <View><ListRow icon="palette" tone="violet" title={THEME_WORDS.title} sub={THEME_WORDS.text} />
      <View style={{ paddingHorizontal: 14, paddingBottom: 14 }}><Segmented full label={THEME_WORDS.title} items={Object.entries(THEME_WORDS.label) as ["system" | "dark" | "light", string][]} value={choice} onChange={setChoice} /></View></View>
  );
}
const STILL = "kb-pause-animations";
const saved = () => { try { return localStorage.getItem(STILL) === "1"; } catch { return false; } };
function MotionRow() {
  const [on, setOn] = useState(saved);
  return <ListRow icon="motion" tone="cyan" title={MOTION_WORDS.title} sub={MOTION_WORDS.text} end={<Toggle name={`${MOTION_WORDS.title}. ${MOTION_WORDS.text}`} on={on}
    onChange={(v) => { setOn(v); try { if (v) localStorage.setItem(STILL, "1"); else localStorage.removeItem(STILL); } catch { /* kept for this visit */ } }} />} />;
}
function ThisApp() {
  return <Card><CardHead icon="phone">This app</CardHead><View><KV k="Version" first>{Constants.expoConfig?.version ?? "not known"}</KV><KV k="Expo SDK">{String(Constants.expoConfig?.sdkVersion ?? "58").split(".")[0]}</KV></View></Card>;
}

/** The runs: a tap shows one. "Start a new paper run" keeps its red chip and its warning. */
function Runs({ levels = false }: { levels?: boolean }) {
  const { run, runs, overview, pickRun } = useRunCtx(), plan = levelPlan(run, overview?.segments);
  const inProgress = runs.some((r) => r.kind === "paper" && LIVE.includes(r.status));
  return (
    <>
      <ListCard label="All runs">
        {runs.map((r) => <RunRow key={r.id} r={r} on={r.id === run.id} pick={runs.length > 1 ? pickRun : undefined} />)}
        {levels && <ListRow to="/settings?s=levels" icon="gauge" tone="blue" title="Levels" sub="What each level allows" />}
        <ListRow to="/start" icon="refresh" tone={inProgress ? "red" : "blue"} title={RUNS_WORDS.start} sub={RUNS_WORDS.startSub(inProgress)} />
      </ListCard>
      <Note>{`${runSentence(run, plan.current, overview?.segments)} ${runStateSentence(run, plan.next ? { level: plan.next.level, from: plan.next.from_session } : null)} ${RUNS_WORDS.old(runs.length)}`}</Note>
      {LIVE.includes(run.status) && <Press accessibilityRole="link" accessibilityLabel={`${RUNS_WORDS.change} Safety.`} onPress={() => openPage("/safety")}><Note>{RUNS_WORDS.change} <T size="cap" tone="accent" style={{ textDecorationLine: "underline" }}>Safety</T>.</Note></Press>}
      <ProfileList />
      <SideRuns />
    </>
  );
}
/** R8-APP-4: the side runs, the ones that are over too, each with why it ended. */
function SideRuns() {
  const router = useRouter(), all = useSideList();
  if (all.unread) return <T tone="text2">{SIDES_UNREAD}</T>;
  return all.length > 0 && <><SectionHead>{`Side runs · ${SIDE_HEAD}`}</SectionHead><ListCard label="Side runs">{all.map((r) => <SideRow key={r.id} r={r} open={() => router.push(`/side/${r.id}` as never)} />)}</ListCard></>;
}
function RunRow({ r, on, pick }: { r: Run; on: boolean; pick?: (id: number) => void }) {
  const t = useTheme(), f = runFacts(r, useRunProfile(r.id, r.kind === "paper").data), x = runTile(r), state = chipLine(r.kind === "paper" ? f.chip : null, x.state);
  return (
    <ListRow lead={<Picture size={40} shapes={ILL[f.kind]} hue={t.profile(f.kind).hue} />} title={x.name} state={on ? { tone: "green", word: "Shown" } : undefined}
      onAct={pick && (() => pick(r.id))} selected={pick ? on : undefined} label={`${x.name}. ${state}. ${x.dates}${f.netsOff.length ? `. Safety nets off: ${f.netsOff.length}` : ""}`} hint={pick && !on ? "Shows this run" : undefined}
      sub={<View style={{ gap: 1 }}><T size="cap" tone="text2">{state}</T><T size="cap" tone="text2">{x.dates}</T>{f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} />}</View>} />
  );
}
function Levels() {
  const t = useTheme(), { run, overview } = useRunCtx(), v = levelsView(run, levelPlan(run, overview?.segments).current, overview?.heartbeat);
  return (
    <Card style={{ gap: t.space[3] }}>
      <CardHead icon="gauge">The levels</CardHead>
      <T size="sm" tone="text2">{v.lead} <T size="sm" tone="accent" accessibilityRole="link" onPress={() => openPage("/rule")}>Rule</T> page.</T>
      {v.levels.map((l) => (
        <View key={l.key} style={{ borderWidth: l.current ? 2 : 1, borderColor: l.current ? t.tone("blue").c : t.c.line, borderRadius: t.radius.row, padding: t.space[4] }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T weight="600">{l.name}</T>{l.current && <Tag>current</Tag>}</View>
          {l.rows.map(([k, x], i) => <KV key={k} k={k} first={!i}>{x}</KV>)}
        </View>))}
      {v.now && <T size="sm">{v.now}</T>}
      <T size="cap" tone="text2">{v.foot}</T>
    </Card>
  );
}
