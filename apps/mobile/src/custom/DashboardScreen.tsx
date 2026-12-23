// A saved Custom profile (the web's profiles/custom/CustomPage.tsx on a phone): its groups in cards that open in place,
// the count of what changed with "Review and save", the optional test on past prices, and the start.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type HostInstance, type ScrollViewInstance, View } from "react-native";
import type { Capabilities, ProfileDetail, SaveResult, Settings } from "@kaibot/shared/profiles/custom/contract";
import { ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import { GROUPS, type GroupId, changed, effective, groupCount, summary } from "@kaibot/shared/profiles/custom/model";
import { profilesRpc } from "@kaibot/shared/profiles/custom/profilesRpc";
import type { RowCtx } from "@kaibot/shared/profiles/custom/rowstate";
import { profileKey, testedWords, universeLive, useCaps } from "@kaibot/shared/profiles/custom/useCaps";
import { NO_ANSWER_SAVE, type SaveState, takeNewer, useCustom } from "@kaibot/shared/profiles/custom/useCustom";
import { TEST_KEY, hasTest, testOn, trialsKey } from "@kaibot/shared/profiles/custom/usePastTest";
import { WIZ, saveLabel, tally } from "@kaibot/shared/profiles/custom/wizardwords";
import { changesWord, netsWord } from "@kaibot/shared/profiles/custom/netlist";
import { GROUP_ICON } from "@kaibot/shared/profiles/groupicons";
import { LOCK } from "../profiles/NetRows";
import { groupColours } from "../profiles/group";
import { RunBadge } from "../profiles/RunBadges";
import { ProfileChip } from "../profiles/RunMenu";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ListCard, SectionHead } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { T } from "../ui/Text";
import { IconChip } from "../ui/Tile";
import { Missing, NetsConfirm, NetsOff, PastTest, PastTestSwitch, SaveLine, StartCustom } from "./parts";
import { AlwaysOnList, SettingRow, groupFields } from "./rows";
import { NetList } from "./NetList";
import { UniverseSheet } from "./UniverseSheet";

const BACK = { label: "Back", to: "/settings" };
export function DashboardScreen() {
  const id = Number(useLocalSearchParams<{ id: string }>().id), good = Number.isInteger(id) && id > 0, caps = useCaps(), prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: good });
  const page = (x: ReactNode) => <Screen back={BACK}>{x}</Screen>;
  if (!good) return page(<Card><T accessibilityRole="alert">This profile does not exist.</T></Card>);
  if (caps.isPending || prof.isPending) return page(<Loading what="the profile" variant="detail" />);
  // a read that fails again keeps what is on the screen: an unsaved draft would go with it
  if (caps.isError && !caps.data) return page(<ErrorState what="The profile settings" error={caps.error} retry={() => void caps.refetch()} />);
  if (prof.isError && !prof.data) return page(<ErrorState what="The profile" error={prof.error} retry={() => void prof.refetch()} />);
  if (!caps.data || !prof.data) return page(<Missing />);
  if (prof.data.kind !== "custom") return page(<Card><T>{`${prof.data.name} is not a Custom profile: its settings are set on its own page.`}</T></Card>);
  return <Dashboard key={prof.data.id} caps={caps.data} p={prof.data} />;
}
const fmtDay = (iso: string) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };

function Dashboard({ caps, p }: { caps: Capabilities; p: ProfileDetail }) {
  const t = useTheme(), qc = useQueryClient(), k = t.profile("custom"), arrived = Number(useLocalSearchParams<{ saved?: string }>().saved) || undefined, scroll = useRef<ScrollViewInstance>(null), inner = useRef<HostInstance>(null), marks = useRef<Record<string, HostInstance | null>>({});
  const [saved, setSaved] = useState<{ settings: Settings; version: number; at: string }>({ settings: p.settings, version: p.version, at: p.updated_at });
  const [open, setOpen] = useState<Record<string, boolean>>({}), [sheet, setSheet] = useState(false), [uni, setUni] = useState<true | null>(null);
  const c = useCustom(caps, p.settings, { id: p.id, name: p.name, baseVersion: saved.version, onSaved: (r: SaveResult) => {
    if (r.saved || r.version > saved.version) setSaved({ settings: r.settings, version: r.version, at: r.updated_at });
    c.reset(r.settings); setSheet(false);
    qc.setQueryData(profileKey(r.id), (old: ProfileDetail | undefined) => ({ ...(old ?? p), ...r }));
    void qc.invalidateQueries({ queryKey: ["profiles"], refetchType: "none" }); void qc.invalidateQueries({ queryKey: trialsKey(r.id) });
    scroll.current?.scrollTo?.({ y: 0 });
  } });
  // W10-2: after a save without an answer the profile is read again, and what is stored is taken over (useCustom.ts)
  const newer = takeNewer(caps, p, saved, c), lost = c.state.kind === "refused" && c.state.text === NO_ANSWER_SAVE;
  if (newer) setSaved(newer);
  useEffect(() => { if (lost) void qc.invalidateQueries({ queryKey: profileKey(p.id) }); }, [lost, qc, p.id]);
  const base = effective(caps, saved.settings), busy = c.state.kind === "saving", ctx: RowCtx = { caps, eff: c.eff, base, busy, errors: c.errors, set: c.set, invalid: c.invalid, openUniverse: universeLive(caps) ? () => setUni(true) : undefined };
  const nChanged = changed(caps, base, c.eff).length, nOff = c.off.length, tests = testOn(caps, c.eff), counted = tally(nChanged, nOff);
  const line: SaveState = c.state.kind === "idle" && arrived ? { kind: "saved", version: arrived, changed: true } : c.state, fresh = !!arrived || c.state.kind === "saved";
  // refused: the sheet makes way, the group opens and its setting (or, with none named, the sentence on top) comes into view
  const [refused, setRefused] = useState<SaveState | null>(null);
  if (c.state.kind === "refused" && refused !== c.state) { const key = c.state.key, g = GROUPS.find((x) => key && x.keys.includes(key)); setRefused(c.state); setSheet(false); if (g && g.id !== "nets") setOpen((o) => ({ ...o, [g.id]: true })); }
  const bad = c.state.kind === "refused" ? c.state.key ?? "" : null;
  useEffect(() => {
    if (bad === null) return;
    const id = setTimeout(() => { const v = marks.current[bad], to = inner.current; if (v && to) v.measureLayout(to, (_x, y) => scroll.current?.scrollTo?.({ y: Math.max(0, y - 120) }), () => {}); else scroll.current?.scrollTo?.({ y: 0 }); }, 300);
    return () => clearTimeout(id);
  }, [bad]);
  const start = p.active_run_id === null ? <StartCustom id={p.id} version={saved.version} dirty={nChanged > 0} /> : null;
  const group = (id: GroupId | "always", title: string, hint: { text: string; warn?: boolean }, body: ReactNode) => {
    const on = !!open[id], g = groupColours(t, id === "always" ? "nets" : id);
    return (
      <View key={id} testID={`group-${id}`}>
        <Press scale={0.985} onPress={() => setOpen((o) => ({ ...o, [id]: !on }))} accessibilityState={{ expanded: on }} accessibilityLabel={`${title}, ${hint.text}${hint.warn ? " (a safety net is off)" : ""}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 60, paddingVertical: 11, paddingHorizontal: 14 }}>
          <IconChip icon={id === "always" ? LOCK : GROUP_ICON[id]} colors={{ c: g.hue, l: g.line, t: g.tint }} tinted />
          <View style={{ flex: 1 }}><T size="sm" weight="600">{title}</T><T size="cap" weight={hint.warn ? "600" : "400"} style={{ color: hint.warn ? t.c.warnText : t.c.text2 }}>{`${hint.warn ? "! " : ""}${hint.text}`}</T></View>
          <View style={{ transform: [{ rotate: on ? "90deg" : "0deg" }] }}><Icon d="chevron" size={18} color={t.c.text3} /></View>
        </Press>
        {on && <View style={{ paddingHorizontal: t.space[4], paddingBottom: t.space[2] }}>{body}</View>}
      </View>
    );
  };
  const nets = groupCount(caps, GROUPS.find((g) => g.id === "nets")!, c.eff);
  return (
    <>
      <Screen back={BACK} tabs scrollRef={scroll} testID="custom" footer={
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><View accessible accessibilityLabel={counted} accessibilityLiveRegion="polite" style={{ flex: 1 }}><T size="sm" weight="600">{changesWord(nChanged)}</T><T size="cap" tone={nOff ? "amber" : "text2"}>{netsWord(nOff)}</T></View><Button primary label={WIZ.review} onPress={() => setSheet(true)} /></View>}>
        <View ref={inner} collapsable={false} style={{ gap: t.space[4] }}>
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[2] }}>
            <T size="xl" accessibilityRole="header" style={{ width: "100%" }}>{p.name}</T>
            <ProfileChip kind="custom" label="Custom" /><Tag>Paper only</Tag>{nOff > 0 && <RunBadge kind="nets" count={nOff} />}
          </View>
          <SaveLine state={line} tests={hasTest(caps) ? testOn(caps, base) : undefined} />
          {fresh && start}
          <PastTest caps={caps} id={p.id} version={saved.version} />
          <ListCard label="Settings">{GROUPS.filter((g) => g.id !== "nets").map((g) => group(g.id, g.title, groupCount(caps, g, c.eff), groupFields(g, ctx).map((f, i) => <View key={f.key} collapsable={false} ref={(v) => { marks.current[f.key] = v; }}><SettingRow f={f} ctx={ctx} first={!i} colour={groupColours(t, g.id).hue} /></View>)))}</ListCard>
          <SectionHead count={`${nets.warn ? "! " : ""}${nets.text}`} countTone={nets.warn ? "amber" : "green"}>Safety nets</SectionHead>
          <NetList ctx={ctx} mark={(key, v) => { marks.current[key] = v; }} />
          <ListCard label="Always on">{group("always", "Always on", { text: `${caps.always_on.length} locked` }, <AlwaysOnList items={caps.always_on} />)}</ListCard>
          {!fresh && start}
        </View>
      </Screen>
      <Sheet open={sheet && c.state.kind !== "confirm" && !(busy && nOff > 0)} onClose={() => setSheet(false)} busy={busy} title={WIZ.review} testID="review-sheet" footer={<>
        {c.blocked && <T size="sm" tone="down" accessibilityRole="alert">{`${WIZ.fix}.`}</T>}
        <Button full primary testID="save" label={saveLabel(saved.version + 1, tests, busy)} busy={busy} disabled={c.blocked} onPress={c.save} /></>}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><IconChip icon={ICON.list} colors={{ c: k.hue, l: k.line }} /><T weight="600" accessibilityRole="header">{WIZ.does}</T></View>
        <T tone="text2">{summary(caps, c.eff)}</T><NetsOff c={c} />
        <T size="sm" weight="600" tone={nOff ? "amber" : "text"}>{counted}</T><T size="cap" tone="text2">{`Version ${saved.version} · saved ${fmtDay(saved.at)}`}</T>
        {hasTest(caps) && <PastTestSwitch on={tests} busy={busy} onChange={(v) => c.set(TEST_KEY, v)} />}
        <T size="cap" tone="text2">{testedWords(tests)}</T>
      </Sheet>
      <UniverseSheet c={c} caps={caps} tab={uni} onClose={() => setUni(null)} />
      <NetsConfirm c={c} />
    </>
  );
}
