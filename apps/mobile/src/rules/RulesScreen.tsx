// R3, the Rules library (the web's pages/Rules.tsx): the first visit's road, the tests left, the rule that trades today,
// examples to start from, then the owner's rules by group. Until the server has the storage, the drafts of this phone.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { experimentView, engineDetail, experimentsFrom, findExperiment } from "@kaibot/shared/experiment";
import { LIVE_TEMPLATE, TEMPLATES, type Template, templateLine } from "@kaibot/shared/ruleTemplates";
import { BUDGET_WHY, GROUPS, type StoredRule, budgetLine, copyName, discarded, groupOfRule, stateLine } from "@kaibot/shared/rules";
import { deviceStore, retire, saveDraft } from "@kaibot/shared/rulesApi";
import { ROAD_CARDS, roadSeen, setRoadSeen, trackChip } from "@kaibot/shared/ruletrack";
import { COUNT_AGAIN, DELETE_ASK, EMPTY_GROUP, NO_STORAGE, TEMPLATES_NOTE } from "@kaibot/shared/ruleWords";
import { useRunCtx } from "../run";
import { useOnce } from "../once";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Icon } from "../ui/Icon";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Row, Rows } from "../ui/Row";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { Btn, Alert, Banner, Group, InfoButton, Note, errText } from "./parts";
import { RulesHead } from "./RulesHead";
import { RULES, go, ruleHref, take } from "./nav";
import { useRulesLibrary } from "./useRulesLibrary";
import { said } from "@kaibot/shared/writes";

export function RulesScreen() {
  const t = useTheme(), { overview } = useRunCtx(), lib = useRulesLibrary();
  const exp = findExperiment("trend_momentum", experimentsFrom(engineDetail(overview?.heartbeat)));
  const [why, setWhy] = useState(false), [road, setRoad] = useState(() => !roadSeen(deviceStore)), [gone, setGone] = useState<string | null>(null);
  // the name of a draft that was just discarded in the builder; it goes with the next visit
  useFocusEffect(useCallback(() => { const g = take()?.discarded ?? null; setGone(g); }, []));
  const start = (x: Template) => go(`${RULES}/new`, { template: x.id });
  return (
    <Screen onRefresh={() => lib.refetch()} testID="rules">
      <RulesHead at="rules" />
      {gone && <Banner alert>{`Discarded the draft “${gone}”.`}</Banner>}
      {road && (
        <Group title="How a rule goes">
          {ROAD_CARDS.map((c, i) => (
            <Card key={c.title}>
              <View style={{ width: 26, height: 26, borderRadius: 13, borderWidth: 1, borderColor: t.c.control, alignItems: "center", justifyContent: "center" }}><T size="cap" tone="text2" maxFontSizeMultiplier={1.1}>{i + 1}</T></View>
              <T size="sm" weight="600">{c.title}</T><Note>{c.text}</Note>
            </Card>
          ))}
          <Btn label="Got it" onPress={() => { setRoadSeen(deviceStore); setRoad(false); }} />
        </Group>
      )}
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
        <T weight="600" style={{ flexShrink: 1 }}>{lib.isPending ? "Tests left this month: …" : budgetLine(lib.data?.budget ?? null)}</T>
        <InfoButton label="Why tests are limited" onPress={() => setWhy(true)} />
      </View>
      {lib.data && !lib.data.storage && <Banner>{NO_STORAGE}</Banner>}
      {lib.isError && <Banner alert><T size="sm">{`Couldn't load your rules. ${NAME} keeps trading.`}</T><Btn label="Try again" onPress={() => { void lib.refetch(); }} /></Banner>}

      <Group title="Current rule · running on paper">
        <Rows label="Current rule"><Row title="Trend momentum" sub={exp ? experimentView(exp).text : "Experiment · paper only"} chevron onPress={() => router.push("/rule" as never)} /></Rows>
        <Btn label="Copy into a draft" onPress={() => start(LIVE_TEMPLATE)} />
      </Group>
      <Group title="Start from">
        <Note>{TEMPLATES_NOTE}</Note>
        <TemplateCards onPick={start} />
      </Group>
      {lib.isPending ? <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading your rules"><Bar h={160} s="card" /></View> : GROUPS.map((g) => {
        const rows = (lib.data?.rules ?? []).filter((r) => !discarded(r) && groupOfRule(r) === g.id);
        if (!rows.length && !EMPTY_GROUP[g.id]) return null;
        return <Group key={g.id} title={g.title}>{rows.length ? <Rows label={g.title}>{rows.map((r) => <RuleRow key={r.id} r={r} />)}</Rows> : <Note>{EMPTY_GROUP[g.id]}</Note>}</Group>;
      })}
      <Sheet open={why} onClose={() => setWhy(false)} title="Why tests are limited">
        {BUDGET_WHY.map((s) => <T key={s}>{s}</T>)}<Note>{COUNT_AGAIN}</Note>
      </Sheet>
    </Screen>
  );
}

/** The "Start from" cards: an example's name, its idea and the rule in words. No figure about the past or the future. */
export function TemplateCards({ onPick }: { onPick: (x: Template) => void }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[3] }}>
      {TEMPLATES.map((x) => (
        <Press key={x.id} scale={0.98} onPress={() => onPick(x)} style={{ minHeight: t.size.row, padding: t.space[4], paddingVertical: t.space[3], gap: t.space[2], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.bg }}>
          <T weight="600">{x.title}</T><T size="cap" tone="text2">{x.idea}</T><T size="sm">{templateLine(x)}</T>
          {x.note && <T size="cap" tone="text2">{x.note}</T>}<T size="sm" weight="600" tone="accent">Start from this ›</T>
        </Press>
      ))}
    </View>
  );
}

function RuleRow({ r }: { r: StoredRule }) {
  const t = useTheme(), [menu, setMenu] = useState(false), draft = r.state === "draft";
  return (
    <View style={{ flexDirection: "row", alignItems: "stretch" }}>
      <View style={{ flex: 1 }}>
        <Row title={r.name} onPress={() => go(ruleHref(r.id))} chevron accessibilityLabel={`${r.name}. ${stateLine(r)}. ${trackChip(r.state)}`}
          sub={<View style={{ gap: t.space[1] }}><Note>{stateLine(r)}</Note><Tag tone="grey">{trackChip(r.state)}</Tag></View>} />
      </View>
      {draft && <>
        <Press onPress={() => setMenu(true)} accessibilityLabel={`More for “${r.name}”`} style={{ width: t.size.tap, alignItems: "center", justifyContent: "center" }}><Icon d="M5 12 H5.01 M12 12 H12.01 M19 12 H19.01" size={20} stroke={3} /></Press>
        <DraftMenu r={r} open={menu} onClose={() => setMenu(false)} />
      </>}
    </View>
  );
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
        <Button full label={dup.isPending ? "Duplicating…" : "Duplicate as a new draft"} disabled={dup.isPending} onPress={() => once((o) => dup.mutate(undefined, o))} />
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
