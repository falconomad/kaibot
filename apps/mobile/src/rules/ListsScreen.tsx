// Rules › Lists (the web's StockLists and MyLists): the owner's own lists and the themes. A list only picks which stocks a
// rule may buy; nothing trades from it. The editor's state is the web's (lib/hooks/useLists.ts).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { TextInput, View } from "react-native";
import Animated, { LinearTransition, ZoomIn } from "react-native-reanimated";
import { LinearGradient } from "expo-linear-gradient";
import { NAME } from "@kaibot/shared/brand";
import { companyName, searchCompanies } from "@kaibot/shared/companies";
import { type HistoryItem, NO_DB, QUESTION, WHEN, historyWords, toAsk, waiting } from "@kaibot/shared/history";
import { type ListEditor, NEW_LIST, checkWords, fitShort, historySymbols } from "@kaibot/shared/hooks/useLists";
import { hueOf } from "@kaibot/shared/hues";
import { MIN, poll } from "@kaibot/shared/poll";
import { LIST_MIN, listFit } from "@kaibot/shared/rules";
import { FILTERS_ON, LISTS_INTRO, LIST_EDIT_NOTE, THEMES_INTRO } from "@kaibot/shared/ruleWords";
import { type Item, MAX_NAME, MAX_TICKERS, isMissingFunction, listWords, rpcErrorText, saveBlocker, savedSymbols } from "@kaibot/shared/tickers";
import { useListEditor } from "@kaibot/shared/webLists";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Tick } from "../ui/Picked";
import { CompanyTile } from "../ui/CompanyTile";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Segmented } from "../ui/Segmented";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { TileStack } from "../ui/TileStack";
import { useStill } from "../ui/motion";
import { buzz } from "../ui/platform";
import { api } from "../webapi";
import { useField } from "./Field";
import { RulesHead } from "./RulesHead";
import { StockSummary } from "./StockSummary";
import { ThemeGrid, ThemeSave, usePick } from "./Themes";
import { Btn, Alert, HueCard, HueIcon, Label, Note, say } from "./parts";
import { RULES, go } from "./nav";

export function ListsScreen() {
  const p = useLocalSearchParams<{ list?: string; themes?: string }>(), ed = useListEditor(), qc = useQueryClient();
  const [tab, setTab] = useState<"lists" | "themes">(p.themes === "1" && !p.list ? "themes" : "lists");
  // the list the address names, or the one a theme was just saved as, is opened once the saved lists have it
  const [want, setWant] = useState<string | null>(p.list ?? null), [asked, setAsked] = useState(p.list), opened = useRef<string | null>(null);
  if (p.list !== asked) { setAsked(p.list); if (p.list) { setWant(p.list); setTab("lists"); } }
  useEffect(() => { const l = want !== opened.current && ed.saved.find((x) => x.name === want); if (l) { opened.current = want; ed.pick(l); } }, [want, ed.saved]); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = usePick((nm) => { opened.current = null; setWant(nm); setTab("lists"); });
  return (
    <Screen testID="lists" onRefresh={() => qc.invalidateQueries({ queryKey: ["tickerLists"] })} footer={tab === "themes" && pick.keys.length ? <ThemeSave pick={pick} /> : undefined}>
      <RulesHead at="lists" />
      <Segmented tabs full label="Show" items={[["lists", "My lists"], ["themes", "Themes"]] as const} value={tab} onChange={setTab} />
      {tab === "lists" ? <MyLists ed={ed} /> : <><Note>{THEMES_INTRO}</Note><ThemeGrid pick={pick} preview /></>}
      <Note>{LISTS_INTRO}</Note>
    </Screen>
  );
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
function MyLists({ ed }: { ed: ListEditor }) {
  const t = useTheme(), still = useStill(), field = useField(), { t: n } = ed, [about, setAbout] = useState<string | null>(null);
  const blocker = saveBlocker(ed.name, ed.items), canSave = !blocker && !ed.same && ed.save.kind !== "saving", missing = ed.lists.isError && isMissingFunction(ed.lists.error);
  const saveNote = ed.save.kind === "error" ? ed.save.text : ed.save.kind === "saved" ? (ed.same ? "Saved. Refused tickers were left out." : "Saved.") : ed.same ? "Saved lists stay here for next time."
    : blocker ?? (n.refused.length ? `Saves the ${n.accepted.length} accepted. Refused tickers are left out.` : `Saves ${plural(n.accepted.length, "ticker")}.`);
  const have = new Set(ed.items.map((i) => i.symbol)), q = ed.draft.trim(), hits = q.length >= 2 && !n.full && !/[,;|]/.test(q) ? searchCompanies(q, 6).filter((h) => !have.has(h.symbol)) : [];
  // each check and its answer is said once
  const states = ed.items.map((i) => `${i.symbol}:${i.state}`).join(), heard = useRef(states);
  useEffect(() => { if (states === heard.current) return; const old = new Set(heard.current.split(",")); heard.current = states; say(checkWords(ed.items.filter((i) => !old.has(`${i.symbol}:${i.state}`)))); }, [states, ed.items]);
  const hue = t.hue(n.total ? hueOf([...have]) : "from"), tint = n.total ? hue : { h: t.c.text, ht: t.c.surface, hl: t.c.line }, busy = ed.del.kind === "busy";
  const usedBy = ed.cur ? ed.usedBy(ed.cur.name) : null, bad = ed.items.filter((i) => i.state !== "accepted"), good = ed.items.filter((i) => i.state === "accepted");
  return (
    <View style={{ gap: t.space[4], padding: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface }}>
      <View style={{ gap: t.space[1] }}><T weight="600" accessibilityRole="header">My lists</T><Note>{`Your own tickers. A rule may buy only from the list it picks. Type any US stock and ${NAME} checks it.`}</Note></View>
      {ed.lists.isPending ? <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading your lists" style={{ gap: t.space[3] }}><Bar h={68} s="box" /><Bar h={68} s="box" /></View> : (
        <View accessibilityRole="radiogroup" accessibilityLabel="Saved lists" style={{ gap: t.space[3] }}>
          {ed.saved.map((l) => { const syms = savedSymbols(l), on = l.name === ed.sel, h = t.hue(hueOf(syms)), used = ed.usedBy(l.name), meta = `${plural(syms.length, "stock")} · ${fitShort(syms.length)}`; return (
            <HueCard key={l.name} hue={h} on={on} onPress={() => { if (!on) ed.pick(l); }} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={`${l.name}. ${[meta, used].filter(Boolean).join(" · ")}`} accessibilityHint={syms.join(", ")} style={{ gap: t.space[1] }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T size="sm" weight="600" numberOfLines={1} style={{ flex: 1 }}>{l.name}</T><Tick on={on} colour={h.h} /></View>
              <TileStack symbols={syms} ring={h.ht} />
              <T size="cap" style={{ color: h.h }}>{meta}</T>{used && <T size="cap">{used}</T>}</HueCard>); })}
          <HueCard hue={{ h: t.c.text, ht: t.c.surface, hl: t.c.lineStrong }} on={ed.isNew} onPress={() => { if (!ed.isNew) ed.pick(null); }} accessibilityRole="radio" accessibilityState={{ selected: ed.sel === NEW_LIST, checked: ed.sel === NEW_LIST }} accessibilityLabel="New list" style={{ gap: t.space[1] }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T weight="600">+</T><T size="sm" weight="600" style={{ flex: 1 }}>New list</T><Tick on={ed.isNew} /></View>
            <T size="cap" tone="text2">{ed.isNew ? (n.total ? "Not saved yet" : "Empty") : "Start from scratch"}</T></HueCard>
        </View>
      )}
      {missing && <Note>{"Saved lists need a database update that isn't applied yet. You can still check tickers and use them."}</Note>}
      {ed.lists.isError && !missing && <><Alert>{`Couldn't load your saved lists: ${rpcErrorText(ed.lists.error)}`}</Alert><Btn label="Try again" onPress={() => { void ed.lists.refetch(); }} /></>}

      <LinearGradient colors={[tint.ht, t.c.surface]} locations={[0, 0.6]} start={{ x: 0, y: 0 }} end={{ x: 0.7, y: 1 }} style={{ gap: t.space[4], padding: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: tint.hl }}>
        <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", alignItems: "baseline", columnGap: t.space[3] }}><T size="sm" weight="600" accessibilityRole="header">{ed.isNew ? "New list" : `Editing “${ed.cur?.name ?? ed.name}”`}</T><T size="cap" weight="600" style={{ color: n.full ? t.c.warnText : n.total ? hue.h : t.c.text2 }}>{`${n.total} of ${MAX_TICKERS} tickers`}</T></View>
        <View style={{ height: 5, borderRadius: 3, backgroundColor: t.c.lineStrong, overflow: "hidden" }}><View style={{ height: 5, width: `${Math.min(1, n.total / MAX_TICKERS) * 100}%`, backgroundColor: tint.h }} /></View>
        <View style={{ gap: t.space[2] }}><Label>List name</Label><TextInput {...field} accessibilityLabel="List name" value={ed.name} maxLength={MAX_NAME} placeholder="e.g. AI infrastructure" autoComplete="off" onChangeText={ed.setName} style={[field.style, { borderRadius: t.radius.pill }]} /></View>
        {usedBy && <Note>{`${usedBy}. ${LIST_EDIT_NOTE}`}</Note>}
        <View style={{ gap: t.space[2] }}>
          <Label>Add stocks</Label>
          <TextInput {...field} accessibilityLabel="Add stocks" value={ed.draft} editable={!n.full} autoCapitalize="none" autoComplete="off" autoCorrect={false} spellCheck={false} returnKeyType="done" submitBehavior="submit" onSubmitEditing={ed.commit}
            placeholder={n.full ? `Full: ${MAX_TICKERS} tickers` : "A company or ticker, or paste: NBIS, CRWV"} onChangeText={ed.setDraft} style={[field.style, { borderRadius: t.radius.pill }]} />
          <Btn label="Add" disabled={n.full || !q} onPress={ed.commit} />
          {hits.length > 0 && <View accessibilityLabel="Matching companies" style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
            {hits.map((h) => <Press key={h.symbol} scale={0.99} accessibilityLabel={`Add ${h.symbol}, ${h.name}`} onPress={() => { buzz("tick"); ed.addSymbol(h.symbol); }} style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], minHeight: 48, paddingHorizontal: t.space[3] }}><CompanyTile symbol={h.symbol} size={28} /><T size="sm" weight="600">{h.symbol}</T><Note numberOfLines={1} style={{ flex: 1 }}>{h.name}</Note><T tone="text2">+</T></Press>)}</View>}
          <T size="cap" tone={n.full || ed.msg ? "amber" : "text2"} accessibilityLiveRegion="polite">{n.full ? `This list is full: ${MAX_TICKERS} tickers is the most ${NAME} can scan in time. Remove one to add another.` : ed.msg ?? "Type a company's name or its ticker and tap it, or paste many tickers at once. Each one is checked as you add it."}</T>
        </View>
        {ed.items.length ? <View accessibilityLabel="Tickers in this list" style={{ gap: t.space[2] }}>
          <View style={{ flexDirection: "row", flexWrap: "wrap", rowGap: t.space[2] }}>
            {good.map((i) => { const nm = i.name || (companyName(i.symbol) !== i.symbol ? companyName(i.symbol) : ""); return (
              <Animated.View key={i.symbol} entering={still ? undefined : ZoomIn.duration(t.duration.slow)} layout={still ? undefined : LinearTransition.duration(t.duration.move)} style={{ flexDirection: "row", width: 92 }}>
                <Press onPress={() => setAbout(i.symbol)} accessibilityLabel={`${i.symbol}${nm ? `, ${nm}` : ""}, about this stock`} style={{ width: 48, alignItems: "center", gap: t.space[1] }}><CompanyTile symbol={i.symbol} size={44} whole /><T size="cap" weight="600">{i.symbol}</T></Press>
                <Remove i={i} ed={ed} /></Animated.View>); })}
          </View>
          {bad.map((i) => <WaitRow key={i.symbol} i={i} ed={ed} />)}
        </View>
          : <View style={{ padding: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderStyle: "dashed", borderColor: t.c.lineStrong }}><Note>{`No tickers yet. A rule's list needs at least as many stocks as the rule holds (${LIST_MIN} to 30).`}</Note></View>}
        {ed.removed && <View accessibilityLiveRegion="polite" style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: t.space[3], paddingLeft: t.space[4], borderRadius: t.radius.pill, backgroundColor: t.c.text }}><T size="sm" style={{ color: t.c.bg }}>{`Removed ${ed.removed.item.symbol}`}</T><Press onPress={ed.undo} accessibilityLabel="Undo" style={{ minHeight: t.size.tap, paddingHorizontal: t.space[4], justifyContent: "center" }}><T size="sm" weight="600" style={{ color: t.c.bg, textDecorationLine: "underline" }}>Undo</T></Press></View>}
        <Note>{!n.total ? "Nothing added yet" : `${n.accepted.length} accepted${n.refused.length ? ` · ${n.refused.length} refused` : ""}${n.checking.length ? ` · ${n.checking.length} checking` : ` · ${listFit(n.accepted.length)}`}`}</Note>
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[3] }}>
          <Button primary={canSave} label={ed.save.kind === "saving" ? "Saving…" : ed.same ? "Saved" : ed.cur ? "Save changes" : "Save list"} disabled={!canSave} onPress={() => void ed.saveList()} />
          <Note tone={ed.save.kind === "error" ? "down" : "text2"} accessibilityLiveRegion="polite" style={{ flexGrow: 1, flexShrink: 1, flexBasis: 160 }}>{saveNote}</Note>
        </View>
        {ed.cur && !ed.deleteMissing() && <Button kind="link" label="Delete list" onPress={ed.askDelete} />}
        {ed.save.kind === "saved" && ed.cur && (savedSymbols(ed.cur).length >= LIST_MIN ? <Button primary label="Use in a new rule ›" onPress={() => go(`${RULES}/new?list=${encodeURIComponent(ed.cur!.name)}`)} /> : <Note>{`Too small for a rule yet: add ${LIST_MIN - savedSymbols(ed.cur).length} more.`}</Note>)}
        {ed.cur && historySymbols(ed.cur).length > 0 && <History symbols={historySymbols(ed.cur)} asked={ed.asked} />}
        {ed.cur && ed.deleteMissing() && <Note>{"Deleting a list needs a database update that isn't applied yet. The list stays saved."}</Note>}
        {ed.del.kind === "error" && <Alert>{ed.del.text}</Alert>}
      </LinearGradient>
      <View accessible style={{ flexDirection: "row", gap: t.space[3], borderTopWidth: 1, borderTopColor: t.c.line, paddingTop: t.space[4] }}><HueIcon name="lock" size={16} color={t.c.up} /><Note style={{ flex: 1 }}><T size="sm" weight="600">Safety filters always on.</T>{` ${FILTERS_ON}`}</Note></View>

      <Sheet open={about !== null} onClose={() => setAbout(null)} title={about ?? ""}>{about && <>{companyName(about) !== about && <T tone="text2">{companyName(about)}</T>}<StockSummary symbol={about} /></>}</Sheet>
      <Sheet open={!!ed.cur && (ed.del.kind === "confirm" || busy)} onClose={ed.cancelDelete} title="Delete list" busy={busy}>
        <T>{`Delete “${ed.cur?.name ?? ""}”? A rule already frozen for its test keeps its own copy.`}</T>
        <Button full label="Keep it" onPress={ed.cancelDelete} /><Button full kind="danger" label={busy ? "Deleting…" : "Delete"} disabled={busy} onPress={() => void ed.deleteList()} />
      </Sheet>
    </View>
  );
}
function Remove({ i, ed, colour }: { i: Item; ed: ListEditor; colour?: string }) {
  const t = useTheme();
  return <Press onPress={() => { buzz("tick"); ed.drop(i.symbol); }} accessibilityLabel={`Remove ${i.symbol}`} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}><Icon d="close" size={14} stroke={2.4} color={colour ?? t.c.text2} /></Press>;
}
/** A ticker that is being checked, waits for the checker, or was refused: a row, so its reason is read whole. */
function WaitRow({ i, ed }: { i: Item; ed: ListEditor }) {
  const t = useTheme(), slow = i.state === "slow", busy = i.state === "checking", why = slow ? "Waiting for the checker" : i.state === "error" ? `Not checked · ${i.reason ?? ""}` : `Refused · ${i.reason ?? ""}`;
  const [bg, line, ink] = busy ? [t.c.surface, t.c.lineStrong, t.c.text2] : slow ? [t.c.warnTint, t.c.warnLine, t.c.warnText] : [t.c.lossTint, t.c.lossLine, t.c.down];
  return (
    <View style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", maxWidth: "100%", gap: t.space[2], minHeight: t.size.tap, paddingLeft: t.space[3], borderRadius: t.radius.row, borderWidth: 1, borderStyle: busy ? "dashed" : "solid", borderColor: line, backgroundColor: bg }}>
      <View accessible accessibilityLabel={busy ? `${i.symbol}, checking` : slow ? `${i.symbol}, waiting for the checker` : `${i.symbol}, refused: ${i.reason ?? ""}`} style={{ flexShrink: 1, flexDirection: "row", alignItems: "center", gap: t.space[2], paddingVertical: t.space[2], paddingRight: busy ? t.space[3] : 0 }}>
        <T size="sm" weight="600" style={i.state === "refused" ? { textDecorationLine: "line-through" } : undefined}>{i.symbol}</T>{busy ? <><Bar w={74} h={12} /><T size="cap" tone="text2">checking</T></> : <T size="sm" style={{ flexShrink: 1, color: ink }}>{why}</T>}
      </View>
      {(slow || i.state === "error") && <Button kind="link" label="Retry" accessibilityLabel={`Retry the check of ${i.symbol}`} onPress={() => ed.retry(i.symbol)} />}
      {!busy && <Remove i={i} ed={ed} colour={slow ? undefined : t.c.down} />}
    </View>
  );
}

/** Ten years of prices for the tickers outside the catalogue (the web's ListHistory): asked once per save, then each one's state. */
function History({ symbols, asked }: { symbols: string[]; asked: { at: number; symbols: string[] } | null }) {
  const t = useTheme(), qc = useQueryClient(), key = ["history", [...symbols].sort().join(",")], open = waiting(qc.getQueryData<HistoryItem[] | null>(key) ?? []);
  const q = useQuery({ queryKey: key, queryFn: () => api.historyStatus(symbols), staleTime: 30_000, refetchOnWindowFocus: false, retry: false, ...poll(open ? MIN : false) });
  const [answered, setAnswered] = useState<number | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null), [later, setLater] = useState(false);
  if (q.isPending) return <Note>Checking the price history…</Note>;
  if (q.data === undefined) return <Alert>{`Couldn't read the price history: ${rpcErrorText(q.error)}`}</Alert>;
  if (q.data === null) return <Note>{NO_DB}</Note>;
  const none = toAsk(q.data), fromSave = asked && answered !== asked.at ? none.filter((s) => asked.symbols.includes(s)) : [], offer = fromSave.length ? fromSave : later ? none : [];
  const settle = () => { if (asked) setAnswered(asked.at); setLater(false); };
  async function request(syms: string[]) {
    setBusy(true); setErr(null);
    try { const by = new Map((await api.requestHistory(syms)).map((i) => [i.symbol, i])); qc.setQueryData<HistoryItem[] | null>(key, (old) => (old ?? []).map((i) => by.get(i.symbol) ?? i)); settle(); }
    catch (e) { setErr(rpcErrorText(e)); } finally { setBusy(false); }
  }
  return (
    <View style={{ gap: t.space[2] }}>
      <Label accessibilityRole="header">Price history for backtesting</Label>
      {offer.length > 0 && <View style={{ gap: t.space[2], padding: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.warnLine, backgroundColor: t.c.warnTint }}><T size="sm" weight="600">{QUESTION}</T><Note>{`${listWords(offer)} ${offer.length === 1 ? "has" : "have"} no price history in ${NAME} yet. ${WHEN}`}</Note>
        <View style={{ flexDirection: "row", gap: t.space[2] }}><Btn primary label={busy ? "Asking…" : "Yes"} disabled={busy} onPress={() => void request(offer)} /><Btn label="Not now" disabled={busy} onPress={settle} /></View></View>}
      {err && <Alert>{err}</Alert>}
      {q.data.filter((i) => !i.inIndex).map((i) => { const w = historyWords(i); return (
        <View key={i.symbol} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[2] }}><T size="sm" accessibilityLabel={`${i.symbol}: ${w.label}${w.detail ? `, ${w.detail}` : ""}`}><T size="sm" weight="600">{i.symbol}</T><T size="sm" tone={i.status === "failed" ? "down" : i.status === "ready" ? "text" : "text2"}>{` ${w.label}`}</T>{w.detail ? <T size="sm" tone="text2">{` · ${w.detail}`}</T> : null}</T>
          {i.status === "failed" && <Button kind="link" label="Ask again" accessibilityLabel={`Ask again for the history of ${i.symbol}`} disabled={busy} onPress={() => void request([i.symbol])} />}</View>); })}
      {!offer.length && none.length > 0 && <Button kind="link" label={`Download history for ${listWords(none)}`} onPress={() => setLater(true)} />}
    </View>
  );
}
