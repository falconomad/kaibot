// R3, the Rules library (the web's pages/Rules.tsx): what runs today first, then what can be started, a rule's way in three
// marks on the first visit, the examples and the owner's rules, each as one row (lib/rulesview.ts). A shortened text opens in
// full in its sheet. Until the server has the storage, the drafts of this phone.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { experimentView, engineDetail, experimentsFrom, findExperiment } from "@kaibot/shared/experiment";
import { LIVE_TEMPLATE, TEMPLATES, type Template, templateLine } from "@kaibot/shared/ruleTemplates";
import { BUDGET_WHY, GROUPS, type StoredRule, copyName, discarded, groupOfRule } from "@kaibot/shared/rules";
import { deviceStore, retire, saveDraft } from "@kaibot/shared/rulesApi";
import { PATH, VIEW_ICON, exampleRow, ruleRow, testsLeft } from "@kaibot/shared/rulesview";
import { ROAD_CARDS, roadSeen, setRoadSeen } from "@kaibot/shared/ruletrack";
import { COUNT_AGAIN, DELETE_ASK, EMPTY_GROUP, NO_STORAGE, TEMPLATES_NOTE } from "@kaibot/shared/ruleWords";
import { said } from "@kaibot/shared/writes";
import { useRunCtx } from "../run";
import { useOnce } from "../once";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CardChip, ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { PathMarks } from "../ui/PathMarks";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { DescribeIdea } from "./DescribeIdea";
import { Alert, Banner, Btn, Note, errText } from "./parts";
import { RulesHead } from "./RulesHead";
import { RULES, go, ruleHref, take } from "./nav";
import { useRulesLibrary } from "./useRulesLibrary";

export function RulesScreen() {
  const t = useTheme(), { overview } = useRunCtx(), lib = useRulesLibrary();
  const exp = findExperiment("trend_momentum", experimentsFrom(engineDetail(overview?.heartbeat)));
  const [sheet, setSheet] = useState<"why" | "path" | "describe" | null>(null), [road, setRoad] = useState(() => !roadSeen(deviceStore)), [gone, setGone] = useState<string | null>(null);
  // the example whose sheet is open; it keeps its words while the sheet leaves
  const [example, setExample] = useState<Template | null>(null), [shown, setShown] = useState(false);
  // the name of a draft that was just discarded in the builder; it goes with the next visit
  useFocusEffect(useCallback(() => { const g = take()?.discarded ?? null; setGone(g); }, []));
  const start = (x: Template) => { setShown(false); go(`${RULES}/new`, { template: x.id }); }, tests = testsLeft(lib.data?.budget ?? null), close = () => setSheet(null);
  return (
    <Screen onRefresh={() => lib.refetch()} testID="rules">
      <RulesHead at="rules" />
      {gone && <Banner alert>{`Discarded the draft “${gone}”.`}</Banner>}

      <ListCard label="Current rule">
        <ListRow to="/rule" lead={<CardChip big icon={VIEW_ICON.trend} tone="violet" />} sub={exp ? experimentView(exp).text : "Experiment · paper only"}
          title={<><T size="cap" tone="text2">Running on paper</T><T size="lg" weight="600">Trend momentum</T></>} />
        <Press scale={0.985} onPress={() => start(LIVE_TEMPLATE)} accessibilityLabel="Copy into a draft" style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 60, paddingHorizontal: 14 }}>
          <Icon d={VIEW_ICON.doc} size={19} color={t.c.accentText} /><T size="sm" style={{ flex: 1 }}>Copy into a draft</T><Icon d="chevron" size={18} color={t.c.text3} /></Press>
      </ListCard>

      <Button full primary label="New rule" icon={<Icon d="plus" size={18} color={t.c.onMain} />} onPress={() => go(`${RULES}/new`)} />
      <ListCard label="Start a rule">
        <ListRow icon={VIEW_ICON.spark} tone="cyan" title="Describe an idea" sub={`Say it in a sentence; ${NAME} fills in the fields`} onPress={() => setSheet("describe")} />
        <ListRow icon={VIEW_ICON.flask} tone="blue" title={lib.isPending ? "Tests left this month: …" : tests.title} sub={lib.isPending ? undefined : tests.sub}
          end={tests.dots.length ? <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", gap: t.space[1] }}>{tests.dots.map((on, i) => <View key={i} style={{ width: 12, height: 12, borderRadius: 6, borderWidth: 1.5, borderColor: on ? t.c.accent : t.c.control, backgroundColor: on ? t.c.accent : "transparent" }} />)}</View> : undefined}
          extra={<Press onPress={() => setSheet("why")} accessibilityLabel="Why tests are limited" style={{ width: 48, alignItems: "center", justifyContent: "center" }}><Icon d={VIEW_ICON.info} size={18} /></Press>} />
      </ListCard>
      {lib.data && !lib.data.storage && <Banner>{NO_STORAGE}</Banner>}

      {road && <><SectionHead action={{ label: "Got it", onPress: () => { setRoadSeen(deviceStore); setRoad(false); } }}>How a rule goes</SectionHead>
        <PathMarks marks={PATH} label="How a rule goes" onPress={() => setSheet("path")} /></>}

      <SectionHead count="not tested for you">Start from an example</SectionHead>
      <ListCard label="Examples to start from">
        {TEMPLATES.map((x) => { const r = exampleRow(x); return <ListRow key={x.id} icon={VIEW_ICON[r.icon]} tone={r.tone} title={r.title} sub={r.sub} onPress={() => { setExample(x); setShown(true); }} />; })}
      </ListCard>

      {lib.isPending ? <ListLoading rows={3} label="Loading your rules" />
        : lib.isError && !lib.data ? <StateCard icon="warn" tone="amber" title="Couldn't load your rules" action={<Btn label="Try again" onPress={() => { void lib.refetch(); }} />}>{`${NAME} keeps trading.`}</StateCard>
        : GROUPS.map((g) => {
          const rows = (lib.data?.rules ?? []).filter((r) => !discarded(r) && groupOfRule(r) === g.id);
          if (!rows.length && !EMPTY_GROUP[g.id]) return null;
          return <View key={g.id} style={{ gap: t.space[4] }}><SectionHead count={rows.length ? String(rows.length) : undefined}>{g.title}</SectionHead>
            {rows.length ? <ListCard label={g.title}>{rows.map((r) => <RuleRow key={r.id} r={r} />)}</ListCard> : <Note>{EMPTY_GROUP[g.id]}</Note>}</View>;
        })}

      <Sheet open={sheet === "why"} onClose={close} title="Why tests are limited">
        {BUDGET_WHY.map((s) => <T key={s}>{s}</T>)}<Note>{COUNT_AGAIN}</Note>
      </Sheet>
      <Sheet open={sheet === "path"} onClose={close} title="How a rule goes"><Steps rows={ROAD_CARDS} /></Sheet>
      <Sheet open={shown} onClose={() => setShown(false)} title={example?.title ?? ""} footer={<Button full primary label="Start from this" onPress={() => { if (example) start(example); }} />}>
        {example && <><T>{example.idea}</T><T>{templateLine(example)}</T>{example.note && <Note>{example.note}</Note>}<Note>{TEMPLATES_NOTE}</Note></>}
      </Sheet>
      <DescribeIdea open={sheet === "describe"} onClose={close} lists={lib.data?.lists ?? []} onDraft={(draft) => go(`${RULES}/new`, { draft })} />
    </Screen>
  );
}

/** A rule's way in full words, one step under the other. */
export function Steps({ rows }: { rows: readonly { title: string; text: string }[] }) {
  const t = useTheme();
  return <View style={{ gap: t.space[4] }}>{rows.map((r) => <View key={r.title} accessible><T weight="600">{r.title}</T><T size="sm" tone="text2">{r.text}</T></View>)}</View>;
}

/** The "Start from" cards: an example's name, its idea and the rule in words. No figure about the past or the future. */
export function TemplateCards({ onPick }: { onPick: (x: Template) => void }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[3] }}>
      {TEMPLATES.map((x) => (
        <Press key={x.id} scale={0.98} onPress={() => onPick(x)} style={{ minHeight: t.size.row, padding: t.space[4], paddingVertical: t.space[3], gap: t.space[2], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.bg }}>
          <T weight="600">{x.title}</T><T size="cap" tone="text2">{x.idea}</T><T size="sm">{templateLine(x)}</T>
          {x.note && <T size="cap" tone="text2">{x.note}</T>}<View style={{ flexDirection: "row", alignItems: "center", gap: 2 }}><T size="sm" weight="600" tone="accent">Start from this</T><Icon d="chevron" size={16} stroke={2.2} color={t.c.accentText} /></View>
        </Press>
      ))}
    </View>
  );
}

function RuleRow({ r }: { r: StoredRule }) {
  const [menu, setMenu] = useState(false), v = ruleRow(r);
  return <ListRow onPress={() => go(ruleHref(r.id))} icon={VIEW_ICON[v.icon]} tone={v.tone} title={v.title} sub={v.sub} label={`${v.title}. ${v.sub}`} extra={r.state === "draft" ? <>
    <Press onPress={() => setMenu(true)} accessibilityLabel={`More for “${r.name}”`} style={{ width: 48, alignItems: "center", justifyContent: "center" }}><Icon d="M5 11 a1 1 0 1 0 .01 0 Z M12 11 a1 1 0 1 0 .01 0 Z M19 11 a1 1 0 1 0 .01 0 Z" size={20} stroke={3} /></Press>
    <DraftMenu r={r} open={menu} onClose={() => setMenu(false)} /></> : undefined} />;
}

/** A draft can be duplicated or deleted (with a confirm). Deleting retires it on the server; no test is involved. */
function DraftMenu({ r, open, onClose }: { r: StoredRule; open: boolean; onClose: () => void }) {
  const qc = useQueryClient(), [ask, setAsk] = useState(false);
  const done = () => { void qc.invalidateQueries({ queryKey: ["rules"] }); };
  const once = useOnce();
  const dup = useMutation({ mutationFn: () => saveDraft(null, copyName(r.name), r.fields, r.why), onSuccess: (s) => { done(); onClose(); go(ruleHref(s.id)); } });
  const del = useMutation({ mutationFn: () => retire(r.id), onSuccess: (ok) => { if (ok) { onClose(); done(); } } });
  return (
    <Sheet open={open} onClose={() => { setAsk(false); onClose(); }} title={r.name} busy={del.isPending}>
      {!ask ? <>
        <Button full label={dup.isPending ? "Duplicating…" : "Duplicate as a new draft"} disabled={dup.isPending} onPress={() => once(() => dup.mutateAsync())} />
        <Button full kind="danger" label="Delete draft…" onPress={() => setAsk(true)} />
      </> : <>
        <T>{DELETE_ASK(r.name)}</T>
        <Button full label="Keep it" onPress={() => setAsk(false)} />
        <Button full kind="danger" label={del.isPending ? "Deleting…" : "Delete the draft"} disabled={del.isPending} onPress={() => del.mutate()} />
      </>}
      {del.data === false && <Note>Deleting needs the rule storage, which is not ready yet.</Note>}
      {(dup.isError || del.isError) && <Alert>{said(dup.error ?? del.error, `Not done: ${errText(dup.error ?? del.error)}. Try again.`)}</Alert>}
    </Sheet>
  );
}
