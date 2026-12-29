// New rule (the web's profiles/builder/NewRule.tsx; an idea made settings, a start made a draft: idea.ts): say the idea in a
// sentence, or start from an empty rule, the standard rule, an old rule card or an example. Every way makes a draft on
// this phone; nothing is saved or started here.
import { useMutation } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { IDEA, NO_LIST, cardOn, noListYet, ideaError, ideaToStart, onList, ownList, startDraft, type Start } from "@kaibot/shared/profiles/builder/idea";
import { ICONS, fromCard } from "@kaibot/shared/profiles/builder/model";
import type { Settings } from "@kaibot/shared/profiles/custom/contract";
import { IDEA_MAX } from "@kaibot/shared/ruleDraft";
import { TEMPLATES } from "@kaibot/shared/ruleTemplates";
import { discarded } from "@kaibot/shared/rules";
import { exampleRow } from "@kaibot/shared/rulesview";
import { useOnce } from "../once";
import { useRulesLibrary } from "../rules/useRulesLibrary";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { Screen } from "../ui/Screen";
import { T } from "../ui/Text";
import { useWhenShown } from "../ui/platform";
import { RULES_BACK, useBuilderCaps } from "./BuilderScreen";
import { Part } from "./Frame";
import { Cap, Card, PickCard } from "./Parts";

export function NewRuleScreen() {
  const t = useTheme(), p = useLocalSearchParams<{ list?: string; card?: string }>(), caps = useBuilderCaps(), [text, setText] = useState(""), [open, setOpen] = useState<"card" | "example" | null>(null), once = useOnce();
  const lib = useRulesLibrary(), old = (lib.data?.rules ?? []).filter((r) => !discarded(r)), lists = lib.data?.lists ?? [], from = lists.find((l) => l.name === p.list), card = old.find((r) => r.id === p.card);
  // the builder takes this page's place: its back goes to Rules
  const start = (settings: Settings, name: string | null, left?: string[], ofCard = false) => { if (caps.data) router.replace(startDraft(caps.data, settings, name, left, ofCard) as never); };
  // "Use" on an old rule card (the Rules page): the card is turned into steps at once
  const used = useRef(false), ready = !!caps.data;
  useEffect(() => { if (card && ready && !used.current) { used.current = true; start(fromCard(card.fields), card.name, undefined, true); } }, [card, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const filled = useWhenShown((r: Start) => start(onList(r.settings, from?.id), r.name, r.left));
  const ask = useMutation({ mutationFn: (x: string) => ideaToStart(x, lists), onSuccess: (r) => { if (typeof r !== "string") filled(r); } });
  if (caps.wait) return <Screen back={RULES_BACK} title="New rule">{caps.wait}</Screen>;
  const noList = noListYet(p.list, from, lib);
  if (noList) return <Screen back={RULES_BACK} title="New rule"><T accessibilityLiveRegion="polite" accessibilityRole={noList === "wait" ? undefined : "alert"}>{NO_LIST[noList](p.list!)}</T>{noList === "failed" && <Button label="Try again" onPress={() => { void lib.refetch(); }} />}</Screen>;
  const idea = text.trim(), answer = typeof ask.data === "string" ? ask.data : ask.isError ? ideaError(ask.error) : null, chevron = (down = false) => <View style={down ? { transform: [{ rotate: "90deg" }] } : undefined}><Icon d={ICONS.go} size={18} color={t.c.text3} /></View>;
  const inside = { gap: t.space[2], paddingLeft: t.space[5] };
  return (
    <Screen back={RULES_BACK} title="New rule" testID="new-rule">
      <Card>
        <Field label={IDEA.label} value={text} placeholder={IDEA.hint} maxLength={IDEA_MAX} multiline style={{ minHeight: 112, paddingVertical: t.space[3], textAlignVertical: "top" }} onChangeText={(x) => { setText(x); if (!ask.isPending) ask.reset(); }} />
        <Button full primary icon={<Icon d={ICONS.spark} size={18} color={t.c.onMain} />} label={ask.isPending ? IDEA.busy : IDEA.go} busy={ask.isPending} disabled={!idea} onPress={() => once(() => ask.mutateAsync(idea))} />
        {answer && <T size="sm" accessibilityLiveRegion="polite" accessibilityRole="alert">{answer}</T>}
        <Cap>{IDEA.note}</Cap>
      </Card>
      <Part name={from ? `Start with your list ${from.name}` : "Or start from"}><View style={{ gap: t.space[2] }}>
        <PickCard role="button" icon={ICONS.plus} title="An empty rule" sub="Go through the 12 steps yourself" end={chevron()} onPress={() => start(onList({}, from?.id), null)} />
        <PickCard role="button" icon={ICONS.trend} title="Trend momentum" sub="The standard rule, yours to change" end={chevron()} onPress={() => start(onList({}, from?.id), "My trend momentum")} />
        {old.length > 0 && <PickCard role="button" icon={ICONS.doc} title="One of my old rule cards" sub={`${old.length} saved`} end={chevron(open === "card")} onPress={() => setOpen(open === "card" ? null : "card")} />}
        {open === "card" && <View style={inside}>{old.map((r) => <PickCard key={r.id} role="button" icon={ICONS.doc} title={r.name} sub={`${r.fields.signals.length} signal${r.fields.signals.length === 1 ? "" : "s"}, ${r.fields.cadence}${from && ownList(r.fields) ? ", its own list" : ""}`} end={chevron()} onPress={() => start(cardOn(r.fields, from?.id), r.name, undefined, true)} />)}</View>}
        <PickCard role="button" icon={ICONS.calm} title="A ready example" sub="Calm stocks, strong year, steady rise and more" end={chevron(open === "example")} onPress={() => setOpen(open === "example" ? null : "example")} />
        {open === "example" && <View style={inside}>{TEMPLATES.slice(1).map((x) => <PickCard key={x.id} role="button" icon={ICONS.trend} title={x.title} sub={exampleRow(x).sub} end={chevron()} onPress={() => start(cardOn(x.fields, from?.id), x.title)} />)}</View>}
      </View></Part>
      <Cap>{IDEA.start}</Cap>
    </Screen>
  );
}
