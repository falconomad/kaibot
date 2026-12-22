// R4, New rule (the web's pages/RuleBuilder.tsx at phone width): six steps on the shared state (lib/hooks/useRuleDraft.ts),
// the living sentence and the path above them, Back and Next below. No field for a price, a size, a stop or an exit, and no
// figure about the future. The draft saves by itself. Android's back, and a swipe from the left edge on an iPhone, go one step
// back; from the first step they leave, and the draft stays.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Stack, router } from "expo-router";
import { type ComponentRef, type ReactNode, useEffect, useRef, useState } from "react";
import { ScrollView, TextInput, View, useWindowDimensions } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { FadeInLeft, FadeInRight } from "react-native-reanimated";
import { NAME } from "@kaibot/shared/brand";
import { STEP_LOOK } from "@kaibot/shared/builderPics";
import { FIELD_KEYS as KEYS, type DraftSave, saveClock } from "@kaibot/shared/hooks/useRuleDraft";
import { oneLine } from "@kaibot/shared/plainLine";
import type { Draft } from "@kaibot/shared/ruleDraft";
import type { Template } from "@kaibot/shared/ruleTemplates";
import { ENTER_MIN, KEEP_FACTOR, LIST_MIN, LOCKED_WHY, NAME_MAX, SIGNALS_MAX, STAY_MAX, type StoredRule, WHY_MAX, autoName, budgetLine, copyName, lockedRows, nyDay, toggleSignal, withEnter, withStay } from "@kaibot/shared/rules";
import { retire, saveDraft } from "@kaibot/shared/rulesApi";
import { DISCARD_NOTE, FIELD_HINTS, FILTER_CHOICES, HAND_PICKED, IDEA_FIRST, LOCK_MEANS, MONTH_LOCKED, ORDERS_LOCKED, PICK_CHOICES, STEPS, TEMPLATES_NOTE, draftedNote, fromExample, holdsNote, neverSells, signalsLeft } from "@kaibot/shared/ruleWords";
import { serverNow } from "@kaibot/shared/serverclock";
import { useRuleDraft } from "@kaibot/shared/webRuleDraft";
import { useRunCtx } from "../run";
import { useOnce } from "../once";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Tick } from "../ui/Picked";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Segmented } from "../ui/Segmented";
import { Sheet } from "../ui/Sheet";
import { RangeSlider } from "../ui/Slider";
import { T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { buzz, useBackCloses } from "../ui/platform";
import { BuilderPin } from "./BuilderPin";
import { ChangeIdea, DescribeIdea } from "./DescribeIdea";
import { useField } from "./Field";
import { ListCheck, ListPicker } from "./ListPick";
import { LockSheet } from "./LockSheet";
import { RankStrip, RulePreview } from "./Preview";
import { TemplateCards } from "./RulesScreen";
import { ThemeGrid, ThemeSave, usePick } from "./Themes";
import { Btn, Alert, Banner, Disclosure, Grid, H2, HueCard, HueIcon, InfoButton, Label, Note, type ViewRef, errText, focusOn } from "./parts";
import { MarketScene, MonthCard, RankGrid, SignalPic, StockWall, WeekStrip } from "./pics";
import { listHref, ruleHref, toRules } from "./nav";
import { said } from "@kaibot/shared/writes";

const LAST = STEPS.length - 1;
export function RuleBuilder({ rule, draft = null, template = null, startList = null }: { rule: StoredRule | null; draft?: Draft | null; template?: Template | null; startList?: string | null }) {
  const t = useTheme(), still = useStill(), field = useField(), { run } = useRunCtx(), qc = useQueryClient(), { height } = useWindowDimensions();
  // a new rule keeps this screen after its first save: there is no address bar to follow
  const d = useRuleDraft({ rule, draft, template, startList, onBorn: () => {} });
  const { lib, fields, setFields, name, setName, why, setWhy, suggested, setSuggested, sug, from, drafted, save, saved, done, check, listSize, maxN, listNote, fittedNote, edit, blocker, menu, words, id } = d;
  const [starters, setStarters] = useState(false), [describe, setDescribe] = useState(false), [sheet, setSheet] = useState(false), [aboutLock, setAboutLock] = useState(false), [discard, setDiscard] = useState(false), [more, setMore] = useState(false);
  // an iPhone shows a second sheet only once the first has left the screen
  const leave = (f: () => void) => { setMore(false); setTimeout(f, t.duration.sheetOut + 250); };
  // a drafted rule opens on its summary (the last step), not on step 1 of 6
  const [{ step, way }, setAt] = useState<{ step: number; way: 0 | 1 | -1 }>({ step: draft ? LAST : 0, way: 0 });
  const content = useRef(0), scroll = useRef<ComponentRef<typeof ScrollView>>(null), head = useRef<ViewRef>(null);
  const setStep = (to: number) => { const n = Math.min(LAST, Math.max(0, to)); if (n !== step) setAt({ step: n, way: n < step ? -1 : 1 }); };
  useEffect(() => {
    if (!way) return;
    scroll.current?.scrollTo({ y: height < 700 ? Math.max(0, content.current - 12) : 0, animated: false }); // a short phone: past the sentence, to the step
    focusOn(head);
  }, [step, way]); // eslint-disable-line react-hooks/exhaustive-deps
  // system back goes one step back; on the first step it is the page's own (the draft is saved already)
  useBackCloses(step > 0, () => setStep(step - 1));
  const edge = Gesture.Pan().runOnJS(true).enabled(step > 0).activeOffsetX(16).failOffsetY([-16, 16]).hitSlop({ left: 0, width: 28 }).onEnd((e) => { if (e.translationX > 60) { buzz("tick"); setStep(step - 1); } });

  const [pick, setPick] = useState<"sp500" | "theme" | "list">(fields.universe), [fromTheme, setFromTheme] = useState<string | null>(null), themeKeys = useState<string[]>([]);
  const idOf = (nm: string | null) => lib.data?.lists.find((l) => l.name === nm)?.id ?? null;
  const themes = usePick((nm) => { setPick("list"); setFromTheme(nm); edit(() => setFields((f) => ({ ...f, universe: "list", list: nm, listId: idOf(nm) }))); }, themeKeys);
  const choose = (v: typeof pick) => {
    if (v !== pick) themeKeys[1]([]);
    setPick(v); setFromTheme(null);
    // choosing a theme starts from no list: the rule picks from the theme's list once it is saved
    edit(() => setFields((f) => (v === "sp500" ? { ...f, universe: "sp500", list: null, listId: null } : v === "theme" ? { ...f, universe: "list", list: null, listId: null } : { ...f, universe: "list" })));
  };
  const [sigFull, setSigFull] = useState(false);
  const signal = (key: string) => { buzz("tick"); setSigFull(false); edit(() => setFields((f) => ({ ...f, signals: toggleSignal(f.signals, key) }))); };
  const level = run.level ?? "balanced", shown = name.trim() || autoName(fields), look = STEP_LOOK[step], hue = t.hue(look.hue), short = height < 700;
  const fits = listNote ? <Note>{listNote}{fittedNote}</Note> : null;

  const steps: (() => ReactNode)[] = [
    () => <>
      <View accessibilityRole="radiogroup" accessibilityLabel="Picks from"><Grid cols={3}>
        {PICK_CHOICES.map((c) => { const on = pick === c.value; return (
          <HueCard key={c.value} hue={on ? hue : undefined} on={on} onPress={() => choose(c.value)} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={c.title} accessibilityHint={c.line}>
            <ChoicePic kind={c.value} /><T size="sm" weight="600" style={{ lineHeight: 19 }}>{c.title}</T></HueCard>); })}
      </Grid></View>
      {pick === "sp500" && <StockWall />}
      {pick === "theme" && <ThemeGrid pick={themes} />}
      {pick === "list" && <>
        {fromTheme && fields.list === fromTheme && <View><Note>{`Saved as your list “${fromTheme}”.`}</Note><Button kind="link" label="Edit it in My lists ›" onPress={() => router.push(listHref(fromTheme) as never)} /></View>}
        <ListPicker value={fields.list} onChange={(v) => edit(() => setFields((f) => ({ ...f, list: v, listId: idOf(v) })))} />
        {fits}
        {check.info && <ListCheck items={check.items} info={check.info} retry={check.retry} holds={fields.enterN} />}
        <Note>{HAND_PICKED}</Note>
      </>}
    </>,
    () => <>
      <Grid cols={2}>
        {Array.from({ length: SIGNALS_MAX }, (_, i) => {
          const key = fields.signals[i], title = key ? menu.find((x) => x.id === key)?.title ?? key : null;
          const inside = <><View style={{ width: 24, height: 24, borderRadius: t.radius.tag, backgroundColor: hue.h, alignItems: "center", justifyContent: "center" }}><T size="cap" weight="700" maxFontSizeMultiplier={1} style={{ color: t.c.bg }}>{i + 1}</T></View>
            <T size="cap" weight={title ? "600" : "500"} tone={title ? "text" : "text2"} style={{ flex: 1 }}>{title ?? (i === 0 ? "tap a card below" : "add one more, if you like")}</T>{title && <T weight="600">×</T>}</>;
          const box = { flexDirection: "row" as const, alignItems: "center" as const, gap: t.space[2], minHeight: 52, flexGrow: 1, paddingHorizontal: t.space[2], paddingVertical: t.space[1], borderWidth: 2, borderRadius: t.radius.input, borderStyle: title ? "solid" as const : "dashed" as const, borderColor: title ? hue.h : t.c.control, backgroundColor: title ? hue.ht : "transparent" };
          return key ? <Press key={i} onPress={() => signal(key)} accessibilityLabel={`Remove ${title}`} style={box}>{inside}</Press> : <View key={i} style={box}>{inside}</View>;
        })}
      </Grid>
      <RankStrip fields={fields} />
      <Grid cols={2}>
        {menu.map((s) => {
          const on = fields.signals.includes(s.id), full = !on && fields.signals.length >= SIGNALS_MAX;
          return (
            <HueCard key={s.id} hue={on ? hue : undefined} on={on} style={full ? { opacity: 0.5 } : undefined} onPress={() => { if (full) { buzz("warn"); setSigFull(true); return; } signal(s.id); }}
              accessibilityRole="checkbox" accessibilityState={{ checked: on, disabled: full }} accessibilityLabel={`${s.title}. ${s.sentence}`}>
              <SignalPic key={String(on)} id={s.id} draw={on} />
              <View style={{ flexDirection: "row", gap: t.space[2] }}><T size="sm" weight="600" style={{ flex: 1, lineHeight: 19 }}>{s.title}</T><Tick on={on} colour={hue.h}>{fields.signals.indexOf(s.id) + 1}</Tick></View>
              <T size="cap" tone="text2">{s.sentence}</T>
            </HueCard>
          );
        })}
      </Grid>
      <Note tone={sigFull ? "amber" : "text2"} accessibilityLiveRegion="polite">{signalsLeft(fields.signals.length, SIGNALS_MAX)}</Note>
    </>,
    () => <>
      {fits}
      <RankGrid n={fields.enterN} m={fields.stayM} size={listSize} />
      <RangeSlider hue={hue} from={1} to={STAY_MAX}
        lo={{ label: "Buys from the top", value: fields.enterN, min: ENTER_MIN, max: maxN, say: `${fields.enterN} stocks`, fewer: "Fewer: Buys from the top", more: "More: Buys from the top", onChange: (v) => edit(() => setFields((f) => withEnter(f, v))) }}
        hi={{ label: "Keeps it until rank", value: fields.stayM, min: fields.enterN, max: STAY_MAX, say: `rank ${fields.stayM}`, fewer: "Sells sooner: Keeps it until rank", more: "Holds longer: Keeps it until rank", onChange: (v) => edit(() => setFields((f) => withStay(f, v))) }} />
      {listSize !== null && listSize >= LIST_MIN && fields.stayM >= listSize && <Note>{neverSells(listSize, fields.stayM)}</Note>}
      {fields.stayM !== Math.min(STAY_MAX, fields.enterN * KEEP_FACTOR) && <Btn label="Keep twice as many as it buys" onPress={() => edit(() => setFields((f) => withStay(f, f.enterN * KEEP_FACTOR)))} />}
      <Note>{holdsNote(fields)}</Note>
    </>,
    () => <>
      <Segmented full label="Decides" items={[["weekly", "Weekly"], ["monthly", "Monthly"]] as const} value={fields.cadence} onChange={(v) => edit(() => setFields((f) => ({ ...f, cadence: v })))} />
      {fields.cadence === "weekly" ? <WeekStrip day={fields.weekday} onChange={(v) => edit(() => setFields((f) => ({ ...f, weekday: v })))} />
        : <><MonthCard today={nyDay(new Date(serverNow()))} /><LockedLine>{MONTH_LOCKED}</LockedLine></>}
      <LockedLine>{ORDERS_LOCKED}</LockedLine>
    </>,
    () => <>
      <View accessibilityRole="radiogroup" accessibilityLabel="Stays out when"><Grid cols={2}>
        {FILTER_CHOICES.map((c) => { const on = fields.filter === c.value; return (
          <HueCard key={c.value} hue={on ? hue : undefined} on={on} onPress={() => edit(() => setFields((f) => ({ ...f, filter: c.value })))} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={`${c.title}. ${c.line}`}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><HueIcon name={c.value === "none" ? "bolt" : "umb"} size={24} color={hue.h} /><Tick on={on} colour={hue.h} /></View>
            <T size="sm" weight="600" style={{ lineHeight: 19 }}>{c.title}</T><T size="cap" tone="text2">{c.line}</T></HueCard>); })}
      </Grid></View>
      <MarketScene filter={fields.filter} />
    </>,
  ];

  // a stored draft can be copied or discarded from here
  const once = useOnce();
  const dup = useMutation({ mutationFn: () => saveDraft(null, copyName(shown), fields, why), onSuccess: (s) => { d.putInLibrary(s); qc.setQueryData(["rule", s.id], s); router.replace(ruleHref(s.id) as never); } });
  const drop = useMutation({ mutationFn: () => retire(id.current!), onSuccess: () => { d.forget(); setDiscard(false); toRules({ discarded: shown }); } });
  const fresh = !rule && drafted === null && from === null && !fields.signals.length && !id.current;
  const filled = KEYS.flatMap((k, i) => (sug(k) ? [i] : []));
  const nameField = (
    <View style={{ gap: t.space[2] }}>
      <Label>Name</Label>
      <TextInput {...field} accessibilityLabel="Name" value={name} maxLength={NAME_MAX} placeholder={autoName(fields)} autoComplete="off" onChangeText={(v) => { setSuggested((s) => s.filter((k) => k !== "name")); edit(() => setName(v)); }} />
      {sug("name") && <Suggested />}
    </View>
  );
  const summary = (
    <View style={{ gap: t.space[4] }}>
      <Card>
        <H2>Your rule in words</H2>
        {words.map((l, i) => { const h = t.hue(STEP_LOOK[i].hue); return (
          <View key={l.label} style={{ gap: t.space[1] }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><View style={{ width: 32, height: 32, borderRadius: t.radius.tag, backgroundColor: h.ht, alignItems: "center", justifyContent: "center" }}><HueIcon name={STEP_LOOK[i].icon} color={h.h} /></View><T size="cap" weight="600" style={{ color: h.h }}>{l.label}</T>{sug(KEYS[i]) && <Suggested />}</View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T size="sm" style={{ flex: 1 }}>{l.text}</T>
              <Press onPress={() => setStep(i)} accessibilityLabel={`Change: ${l.label}`} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}><HueIcon name="pen" color={t.c.text2} /></Press></View>
          </View>); })}
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1], borderTopWidth: 1, borderTopColor: t.c.line, paddingTop: t.space[2] }}><Note style={{ flex: 1 }}>{blocker ?? budgetLine(lib.data?.budget ?? null)}</Note><InfoButton label="What locking means" onPress={() => setAboutLock(true)} /></View>
      </Card>
      {nameField}
      <View style={{ gap: t.space[2] }}>
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[2] }}><T size="lg" weight="600" accessibilityRole="header">Why should this work?</T>{sug("why") && <Suggested />}</View>
        <Note>{FIELD_HINTS.why}</Note>
        <TextInput {...field} accessibilityLabel="Why should this work?" multiline submitBehavior="blurAndSubmit" maxLength={WHY_MAX} value={why} placeholder="e.g. Steady leaders keep leading for a few months."
          onChangeText={(v) => { setSuggested((s) => s.filter((k) => k !== "why")); edit(() => setWhy(oneLine(v))); }} style={[field.style, { minHeight: 76, textAlignVertical: "top" }]} />
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><View style={{ flex: 1, height: 4, borderRadius: 2, backgroundColor: t.c.lineStrong, overflow: "hidden" }}><View style={{ height: 4, width: `${(why.length / WHY_MAX) * 100}%`, backgroundColor: hue.h }} /></View><T size="cap" tone="text2">{`${why.length} of ${WHY_MAX}`}</T></View>
      </View>
      <RulePreview fields={fields} />
      <LockedRows level={level} />
    </View>
  );
  const pin = <BuilderPin fields={fields} step={step} done={done} go={setStep} />;
  const next = step < 5 ? STEP_LOOK[step + 1] : null, nextHue = next && t.hue(next.hue);
  return (
    <Screen fixed tabs testID="builder" footer={
      <View style={{ gap: t.space[3] }}>
        {step === 0 && pick === "theme" && <ThemeSave pick={themes} />}
        <View style={{ flexDirection: "row", gap: t.space[3] }}>
          <Button label="Back" disabled={step === 0} onPress={() => setStep(step - 1)} style={{ paddingHorizontal: t.space[4], minWidth: 88 }} />
          {next && nextHue ? <Button primary style={{ flex: 1, paddingHorizontal: t.space[3] }} label={`Next: ${STEPS[step + 1].split(",")[0]}`} onPress={() => setStep(step + 1)}
            icon={<View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: nextHue.ht, alignItems: "center", justifyContent: "center" }}><HueIcon name={step === 4 ? "lock" : next.icon} size={16} color={nextHue.h} /></View>} />
            : <Button primary style={{ flex: 1 }} label="Lock and test…" disabled={!!blocker} hint={blocker ?? undefined} onPress={() => setSheet(true)} />}
        </View>
      </View>}>
      <Stack.Screen options={{ gestureEnabled: step === 0 }} />
      <GestureDetector gesture={edge}><View style={{ flex: 1, margin: -t.space[4] }} collapsable={false}>
        <View style={{ paddingHorizontal: t.space[4], paddingTop: t.space[2] }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], minHeight: t.size.tap }}>
            <Press onPress={() => toRules()} accessibilityRole="link" accessibilityLabel="Back to Rules" style={{ width: t.size.tap, height: t.size.tap, marginLeft: -t.space[3], alignItems: "center", justifyContent: "center" }}><T size="lg" tone="accent">‹</T></Press>
            <T size="lg" weight="600" numberOfLines={1} accessibilityRole="header" accessibilityLabel={`${rule ? "Draft rule" : "New rule"}: ${shown}`} style={{ flex: 1 }}>{shown}</T>
            <SaveDot save={save} local={rule?.local === true} />
          </View>
          {!short && !fresh && step < LAST && pin}
        </View>
        <ScrollView ref={scroll} style={{ flex: 1 }} contentContainerStyle={{ padding: t.space[4], gap: t.space[3], paddingBottom: t.space[8] }} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" showsVerticalScrollIndicator={false}>
          {fresh && step === 0 && (
            <Card><H2>Start from your words</H2><Note>{IDEA_FIRST}</Note>
              <Btn primary label="Describe an idea…" onPress={() => setDescribe(true)} /><Btn label="Start from an example…" onPress={() => setStarters(true)} />
              <Note>Or fill in the fields yourself below.</Note></Card>
          )}
          {save.kind === "error" && <Alert>{`${said({ message: save.text }, `Not saved: ${save.text}.`)} Your changes are still here; they are saved again with the next change.`}</Alert>}
          {from !== null && drafted === null && <Banner style={{ paddingVertical: 0 }}><Disclosure title={`Started from the example “${from}”`}><Note>{fromExample(suggested.length > 0)}</Note></Disclosure></Banner>}
          {drafted !== null && <>
            <Banner style={{ paddingVertical: 0 }}><Disclosure title={`Drafted from your words${suggested.length ? ": check the fields marked suggested" : ""}`}>
              <T size="sm">{`“${drafted}”`}</T>
              {filled.length > 0 && <View accessibilityLabel="Filled in from your words" style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>{filled.map((i) => { const h = t.hue(STEP_LOOK[i].hue); return <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: t.space[2], paddingVertical: 4, borderRadius: t.radius.pill, backgroundColor: h.ht }}><HueIcon name={STEP_LOOK[i].icon} size={16} color={h.h} /><T size="cap" weight="600" style={{ color: h.h }}>{STEPS[i]}</T></View>; })}</View>}
              <Note>{draftedNote(suggested.length > 0)}</Note></Disclosure></Banner>
            <ChangeIdea fields={fields} lists={lib.data?.lists ?? []} onDraft={(x) => { d.takeDraft(x); setStep(LAST); }} before={drafted} />
          </>}
          {(short || fresh || step === LAST) && pin}
          <View onLayout={(e) => { content.current = e.nativeEvent.layout.y; }}><Animated.View key={step} entering={still || !way ? undefined : (way > 0 ? FadeInRight : FadeInLeft).duration(t.duration.move)} style={{ gap: t.space[3] }}>
            {step < LAST ? <>
              <View ref={head} accessible accessibilityRole="header" accessibilityLabel={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}${sug(KEYS[step]) ? ", suggested" : ""}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
                <T size="lg" weight="600">{STEPS[step]}</T>{sug(KEYS[step]) && <Suggested />}<T size="cap" tone="text2" style={{ marginLeft: "auto" }}>{`Step ${step + 1} of ${STEPS.length}`}</T></View>
              <Note>{[FIELD_HINTS.from, FIELD_HINTS.look, FIELD_HINTS.hold, FIELD_HINTS.when, FIELD_HINTS.out][step]}</Note>
              {steps[step]()}
            </> : <><View ref={head} accessible><T size="cap" tone="text2">{`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}`}</T></View>{summary}</>}
          </Animated.View></View>
          {!fresh && <View style={{ flexDirection: "row" }}><Btn label="More" onPress={() => setMore(true)} /></View>}
          {dup.isError && <Alert>{said(dup.error, `Not copied: ${errText(dup.error)}. Try again.`)}</Alert>}
        </ScrollView>
      </View></GestureDetector>

      {/* the four ways out of a step (clean-up, 22 Dec 2026); each closes this sheet before its own opens */}
      <Sheet open={more} onClose={() => setMore(false)} title="More">
        <Button full label="Start from an example…" onPress={() => { leave(() => setStarters(true)); }} /><Button full label="Describe an idea…" onPress={() => { leave(() => setDescribe(true)); }} />
        {id.current && <><Button full label={dup.isPending ? "Copying…" : "Duplicate"} disabled={dup.isPending} onPress={() => { leave(() => once((o) => dup.mutate(undefined, o))); }} /><Button full kind="danger" label="Discard draft…" onPress={() => { leave(() => setDiscard(true)); }} /></>}
      </Sheet>
      <Sheet open={aboutLock} onClose={() => setAboutLock(false)} title="What locking means">{LOCK_MEANS.map((x) => <T key={x}>{x}</T>)}</Sheet>
      <Sheet open={discard} onClose={() => setDiscard(false)} title="Discard this draft?" busy={drop.isPending}>
        <T>{`“${shown}” ${DISCARD_NOTE}`}</T>
        {drop.isError && <Alert>{said(drop.error, `Not discarded: ${errText(drop.error)}. Try again.`)}</Alert>}
        {drop.data === false && <Note>Discarding needs the rule storage, which is not ready yet.</Note>}
        <Button full label="Keep it" onPress={() => setDiscard(false)} /><Button full kind="danger" label={drop.isPending ? "Discarding…" : "Discard draft"} disabled={drop.isPending} onPress={() => drop.mutate()} />
      </Sheet>
      <Sheet open={starters} onClose={() => setStarters(false)} title="Start from an example"><Note>{`${TEMPLATES_NOTE} It replaces what is on the card now.`}</Note><TemplateCards onPick={(x) => { d.takeTemplate(x); setStarters(false); }} /></Sheet>
      <DescribeIdea open={describe} onClose={() => setDescribe(false)} onDraft={(x) => { d.takeDraft(x); setStep(LAST); }} lists={lib.data?.lists ?? []} />
      {id.current && <LockSheet open={sheet} onClose={() => setSheet(false)} id={id.current} name={shown} planSha={saved?.planSha ?? null} planText={saved?.planText ?? null} fields={fields} why={why} blocker={blocker} budget={lib.data?.budget ?? null} ideasTested={lib.data?.ideasTested ?? null} />}
    </Screen>
  );
}

/** A field the drafter or an example filled and the owner has not changed yet. */
const Suggested = () => <Tag tone="amber">suggested</Tag>;
/** Something kaibo sets, with a padlock. */
export function LockedLine({ children }: { children: string }) {
  const t = useTheme();
  return <View style={{ flexDirection: "row", gap: t.space[2] }}><HueIcon name="lock" size={16} color={t.c.text3} /><Note style={{ flex: 1 }}>{children}</Note></View>;
}
export function LockedRows({ level }: { level: Parameters<typeof lockedRows>[0] }) {
  const t = useTheme();
  return (
    <Card>
      <H2>{`${NAME} sets these`}</H2>
      {lockedRows(level).map((r) => <View key={r.label} accessible style={{ flexDirection: "row", gap: t.space[3], paddingVertical: t.space[2], borderBottomWidth: 1, borderBottomColor: t.c.line }}><HueIcon name="lock" size={16} color={t.c.text3} /><View style={{ flex: 1 }}><T>{r.label}</T><T tone="text2">{r.value}</T></View></View>)}
      <Note>{LOCKED_WHY}</Note>
    </Card>
  );
}
function ChoicePic({ kind }: { kind: "sp500" | "theme" | "list" }) {
  const t = useTheme(), dot = (h: string, size: number, i: number, style?: object) => <View key={i} style={[{ width: size, height: size, borderRadius: size > 20 ? 8 : size / 2, backgroundColor: t.hue(h).h }, style]} />;
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ height: 40 }}>
      {kind === "sp500" ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 4, width: 70 }}>{["from", "hold", "when", "why", "look", "XLB", "out", "XLF"].map((h, i) => dot(h, 14, i))}</View>
        : kind === "theme" ? <View style={{ flexDirection: "row" }}>{["XLB", "look", "why", "when"].map((h, i) => dot(h, 32, i, { borderWidth: 2, borderColor: t.c.surface, marginLeft: i ? -16 : 0 }))}</View>
        : <View style={{ gap: 4 }}>{["XLF", "out", "hold"].map((h, i) => <View key={h} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>{dot(h, 10, i)}<View style={{ width: 40, height: 4, borderRadius: 2, backgroundColor: t.c.control }} /></View>)}</View>}
    </View>
  );
}
/** The save state as a dot and one word; a reader hears the whole sentence. */
function SaveDot({ save, local }: { save: DraftSave; local: boolean }) {
  const t = useTheme();
  const [word, long, dot] = save.kind === "saving" ? ["Saving", "Saving…", "transparent"]
    : save.kind === "saved" ? (save.local ? ["On device", `Draft saved on this device at ${saveClock(save.at)}. Rule storage is not ready yet.`, t.c.control] : ["Saved", `Draft saved at ${saveClock(save.at)}.`, t.c.text])
    : save.kind === "error" ? ["Not saved", "Not saved.", t.c.fail]
    : local ? ["On device", "Draft · saved on this device only.", t.c.control] : ["Draft", "A draft saves by itself and costs nothing until you test it.", t.c.control];
  return <View accessible accessibilityLabel={long} accessibilityLiveRegion="polite" style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: dot, borderWidth: save.kind === "saving" ? 1.5 : 0, borderColor: t.c.text2 }} /><T size="cap" tone={save.kind === "error" ? "text" : "text2"}>{word}</T></View>;
}
