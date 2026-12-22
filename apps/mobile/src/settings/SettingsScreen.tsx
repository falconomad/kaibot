// Settings (the web's pages/Settings.tsx): one page of groups, each card in its hue; "Devices and notifications" and
// "Levels" are their own short pages (/settings?s=device), and every group's address opens it alone, with a way back.
import Constants from "expo-constants";
import { useLocalSearchParams, useRouter } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { levelPlan } from "@kaibot/shared/derive";
import { ILL } from "@kaibot/shared/profiles/ill";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { ACCOUNT_LINE, LIVE, MOTION_WORDS, RUNS_WORDS, SECTIONS, type SectionId, THEME_WORDS, levelsView, runSentence, runStateSentence, runTile } from "@kaibot/shared/settingsview";
import { PIC } from "@kaibot/shared/tileicons";
import type { Run } from "@kaibot/shared/types";
import { useRunCtx } from "../run";
import { useTheme, useThemeChoice } from "../theme";
import { ProfileList } from "../profiles/ProfileList";
import { RunBadge } from "../profiles/RunBadges";
import { Button } from "../ui/Button";
import { FillCard } from "../ui/Card";
import { Icon } from "../ui/Icon";
import { KV } from "../ui/KV";
import { Tag } from "../ui/Pill";
import { Row, Rows } from "../ui/Row";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Segmented } from "../ui/Segmented";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { SectionHead } from "../ui/Cards";
import { CardHead, IconChip, Picture, TileCard } from "../ui/Tile";
import { Toggle } from "../ui/Toggle";
import { SignOut } from "./MoreScreen";
import { NotificationsCard } from "./NotificationsCard";
import { PeopleCard } from "./People";
import { TwoFactorCard } from "./TwoFactor";

const isSection = (v: unknown): v is SectionId => SECTIONS.some((x) => x.id === v);

export function SettingsScreen() {
  const { s } = useLocalSearchParams<{ s?: string }>(), section = isSection(s) ? s : null, router = useRouter(), t = useTheme();
  if (section) return (
    <Screen key={section} anchor="more" back={{ label: "Settings", to: "/settings" }} tabs={false} title={SECTIONS.find((x) => x.id === section)!.label}>
      <Section id={section} />
    </Screen>
  );
  const Group = (label: string, children: ReactNode) => <View key={label} style={{ gap: t.space[3], marginTop: t.space[1] }}><SectionHead>{label}</SectionHead>{children}</View>;
  return (
    <Screen anchor="more" title="Settings" testID="settings">
      {Group("Appearance", <Section id="appearance" />)}
      {Group("This device", <TileCard role="link" tone="cyan" title="Devices and notifications" sub="This app, notifications" pic={<Picture shapes={PIC.devices} hue={t.tone("cyan").c} />} onPress={() => router.push("/settings?s=device")} />)}
      {Group("Runs and profiles", <><Section id="runs" /><TileCard role="link" tone="blue" title="Levels" sub="What each level allows" lead={<IconChip icon="gauge" />} onPress={() => router.push("/settings?s=levels")} /></>)}
      {Group("People", <Section id="people" />)}
      {Group("Sign-in", <Section id="signin" />)}
      {Group("Account", (
        <FillCard tone="violet" style={{ gap: t.space[3] }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><IconChip icon="user" tone="violet" /><T size="sm" tone="text2" style={{ flex: 1 }}>{ACCOUNT_LINE}</T></View>
          <SignOut full />
        </FillCard>))}
    </Screen>
  );
}
function Section({ id }: { id: SectionId }): ReactNode {
  switch (id) {
    case "appearance": return <><ThemeCard /><MotionCard /></>;
    case "device": return <><NotificationsCard /><ThisApp /></>;
    case "people": return <PeopleCard />;
    case "signin": return <TwoFactorCard />;
    case "runs": return <Runs />;
    case "levels": return <Levels />;
  }
}
function ThemeCard() {
  const { choice, setChoice } = useThemeChoice();
  return (
    <FillCard tone="violet">
      <CardHead icon="palette" tone="violet">{THEME_WORDS.title}</CardHead><T size="sm" tone="text2">{THEME_WORDS.text}</T>
      <Segmented label={THEME_WORDS.title} items={Object.entries(THEME_WORDS.label) as ["system" | "dark" | "light", string][]} value={choice} onChange={setChoice} />
    </FillCard>
  );
}
const STILL = "kb-pause-animations";
const saved = () => { try { return localStorage.getItem(STILL) === "1"; } catch { return false; } };
function MotionCard() {
  const t = useTheme(), [on, setOn] = useState(saved);
  return (
    <FillCard tone="violet" style={{ flexDirection: "row", alignItems: "center", gap: t.space[4] }}>
      <View style={{ flex: 1 }}><CardHead icon="motion" tone="violet">{MOTION_WORDS.title}</CardHead><T size="sm" tone="text2">{MOTION_WORDS.text}</T></View>
      <Toggle name={`${MOTION_WORDS.title}. ${MOTION_WORDS.text}`} on={on} onChange={(v) => { setOn(v); try { if (v) localStorage.setItem(STILL, "1"); else localStorage.removeItem(STILL); } catch { /* kept for this visit */ } }} />
    </FillCard>
  );
}
function ThisApp() {
  return <FillCard tone="blue"><CardHead icon="phone">This app</CardHead><View><KV k="Version" first>{Constants.expoConfig?.version ?? "not known"}</KV><KV k="Expo SDK">{String(Constants.expoConfig?.sdkVersion ?? "58").split(".")[0]}</KV></View></FillCard>;
}

function Runs() {
  const t = useTheme(), router = useRouter(), { run, runs, overview, pickRun } = useRunCtx(), plan = levelPlan(run, overview?.segments), [pick, setPick] = useState(false);
  const inProgress = runs.some((r) => r.kind === "paper" && LIVE.includes(r.status));
  return (
    <>
      <FillCard tone="blue">
        <CardHead icon="trend">This run</CardHead>
        <T>{runSentence(run, plan.current)}</T>
        <T>{runStateSentence(run, plan.next ? { level: plan.next.level, from: plan.next.from_session } : null)}</T>
        {runs.length > 1 && pickRun && <Button small label={`Run shown: ${run.label ?? `Run ${run.id}`}`} hint="Opens the runs" icon={<Icon d="chevronDown" size={16} />} style={{ backgroundColor: t.c.surface }} onPress={() => setPick(true)} />}
        <Press accessibilityRole="link" accessibilityLabel={`${RUNS_WORDS.change} Safety.`} onPress={() => router.navigate("/safety")}><T size="cap" tone="text2">{RUNS_WORDS.change} <T size="cap" tone="accent" style={{ textDecorationLine: "underline" }}>Safety</T>.</T></Press>
      </FillCard>
      <Sheet open={pick} onClose={() => setPick(false)} title="Run shown">
        <Rows label="Run shown">{runs.map((r) => <Row key={r.id} title={r.label ?? `Run ${r.id}`} sub={runTile(r, false).state} end={r.id === run.id ? <Icon d="check" color={t.c.accentText} /> : undefined} onPress={() => { pickRun?.(r.id); setPick(false); }} />)}</Rows>
      </Sheet>
      <T weight="600" accessibilityRole="header">{`All runs (${runs.length})`}</T>
      <T size="sm" tone="text2">{RUNS_WORDS.old(runs.length)}</T>
      {runs.map((r) => <RunTile key={r.id} r={r} on={r.id === run.id} />)}
      <TileCard role="link" tone={inProgress ? "red" : "blue"} title={RUNS_WORDS.start} sub={RUNS_WORDS.startSub(inProgress)} lead={<IconChip icon="refresh" tone={inProgress ? "red" : "blue"} />} onPress={() => router.push("/start")} />
      <ProfileList />
    </>
  );
}
function RunTile({ r, on }: { r: Run; on: boolean }) {
  const t = useTheme(), f = runFacts(r, useRunProfile(r.id, r.kind === "paper").data), x = runTile(r, on), k = t.profile(f.kind), live = x.live && r.kind === "paper";
  return (
    <TileCard title={x.name} selected={on} chevron={false} colors={live ? [k.fill, k.tint] : [t.c.surface, t.c.surface]} line={live ? k.line : t.c.line} ink={k.hue} lead={<Picture shapes={ILL[f.kind]} hue={k.hue} />}
      sub={<View style={{ gap: 2 }}>
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[2] }}>{r.kind === "paper" && <T size="cap" weight="600" style={{ color: k.hue }}>{f.chip}</T>}<T size="sm" tone="text2">{x.state}</T></View>
        <T size="sm" tone="text2">{x.dates}</T>{f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} />}
      </View>} />
  );
}
function Levels() {
  const t = useTheme(), router = useRouter(), { run, overview } = useRunCtx(), v = levelsView(run, overview, levelPlan(run, overview?.segments).current, overview?.heartbeat);
  return (
    <FillCard tone="blue" style={{ gap: t.space[3] }}>
      <CardHead icon="gauge">The levels</CardHead>
      <T size="sm" tone="text2">{v.lead} <T size="sm" tone="accent" accessibilityRole="link" onPress={() => router.navigate("/rule")}>Rule</T> page.</T>
      {v.levels.map((l) => (
        <View key={l.key} style={{ borderWidth: l.current ? 2 : 1, borderColor: l.current ? t.tone("blue").c : t.tone("blue").l, borderRadius: t.radius.row, padding: t.space[4] }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T weight="600">{l.name}</T>{l.current && <Tag>current</Tag>}</View>
          {l.rows.map(([k, x], i) => <KV key={k} k={k} first={!i}>{x}</KV>)}
        </View>))}
      {v.now && <T size="sm">{v.now}</T>}
      <T size="cap" tone="text2">{v.foot}</T>
    </FillCard>
  );
}
