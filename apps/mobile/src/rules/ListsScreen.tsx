// Rules › Lists (the web's StockLists and MyLists): the owner's own lists and the themes. A list only picks which stocks a
// rule may buy; nothing trades from it. The editor's state is the web's (lib/hooks/useLists.ts).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { TextInput, View } from "react-native";
import Animated, { LinearTransition, ZoomIn } from "react-native-reanimated";
import { NAME } from "@kaibot/shared/brand";
import { companyName, searchCompanies } from "@kaibot/shared/companies";
import { type HistoryItem, NO_DB, QUESTION, WHEN, historyWords, toAsk, waiting } from "@kaibot/shared/history";
import { type ListEditor, checkWords, fitLine, fitShort, historySymbols } from "@kaibot/shared/hooks/useLists";
import { groupLook, hueOf } from "@kaibot/shared/hues";
import { MIN, poll } from "@kaibot/shared/poll";
import { listAsNewRule } from "@kaibot/shared/profiles/builder/paths";
import { outside, outsideWords } from "@kaibot/shared/profiles/custom/universe";
import { useWhileOpen } from "@kaibot/shared/profiles/useStart";
import { LIST_MIN } from "@kaibot/shared/rules";
import { FILTERS_ON, LISTS_INTRO, LIST_EDIT_NOTE, THEMES_INTRO } from "@kaibot/shared/ruleWords";
import { VIEW_ICON } from "@kaibot/shared/rulesview";
import { type Item, MAX_NAME, MAX_TICKERS, isMissingFunction, listWords, rpcErrorText, saveBlocker, savedSymbols } from "@kaibot/shared/tickers";
import { useListEditor } from "@kaibot/shared/webLists";
import { Back } from "../ui/Back";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../ui/Cards";
import { CompanyTile } from "../ui/CompanyTile";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { TileStack } from "../ui/TileStack";
import { UnderTabs } from "../ui/UnderTabs";
import { useStill } from "../ui/motion";
import { buzz, useBackCloses } from "../ui/platform";
import { api } from "../webapi";
import { useField } from "./Field";
import { RulesHead } from "./RulesHead";
import { StockSummary } from "./StockSummary";
import { ThemeGrid, ThemeSave, usePick } from "./Themes";
import { Btn, Alert, HueIcon, Label, Note, say } from "./parts";
import { go } from "./nav";

/** The new list that is being typed, kept on this phone until it is saved: the phone may end the app meanwhile. */
const TYPED = "kb.list-typed.v1";
const typed = (): { name: string; symbols: string[] } | null => {
  try {
    const x = JSON.parse(localStorage.getItem(TYPED) ?? "null");
    return x && Array.isArray(x.symbols) ? { name: String(x.name ?? ""), symbols: x.symbols.map(String) } : null;
  } catch { return null; }
};
const keepTyped = (x: string | null) => { try { if (x) localStorage.setItem(TYPED, x); else localStorage.removeItem(TYPED); } catch { /* kept for this visit */ } };

/** The lists and the themes; a list's editor is a step of its own (`at`: the saved list it edits, "" a new one), and Android's
 *  back returns from it to the lists. */
export function ListsScreen() {
  const p = useLocalSearchParams<{ list?: string; new?: string; themes?: string }>(), ed = useListEditor(), qc = useQueryClient();
  const [tab, setTab] = useState<"lists" | "themes">(p.themes === "1" && !p.list ? "themes" : "lists");
  const [at, setAt] = useState<string | null>(p.list ?? (p.new === "1" ? "" : null)), [asked, setAsked] = useState(p.list), opened = useRef<string | null>(null);
  if (p.list !== asked) { setAsked(p.list); if (p.list) { setAt(p.list); setTab("lists"); } }
  // the list is picked once the saved lists have it, and once only: what is typed in it stays while the owner looks elsewhere
  useEffect(() => {
    if (at === null) { // deleted, or saved under another name meanwhile: the name can be opened again
      if ((opened.current && ed.isNew) || (ed.landed !== null && ed.save.kind === "saved")) opened.current = null;
      else if (ed.landed !== null) opened.current = ed.sel; // changed since the save: the editor holds the list of that name
      if (ed.landed !== null) ed.left();
      return;
    }
    if (at === opened.current) return;
    if (at === "") {
      const was = typed();
      opened.current = ""; ed.pick(null);
      if (was) { ed.setName(was.name); if (was.symbols.length) ed.addSymbol(was.symbols.join(" ")); }
      return;
    }
    const l = ed.saved.find((x) => x.name === at);
    if (l) { opened.current = at; if (ed.sel !== at) ed.pick(l); }
  }, [at, ed.saved, ed.landed]); // eslint-disable-line react-hooks/exhaustive-deps
  // the new list as it is typed, for the next start of the app; gone once it is saved, emptied or left for another list
  const typing = JSON.stringify({ name: ed.name, symbols: ed.items.map((i) => i.symbol) }), kept = useRef(false);
  useEffect(() => {
    const some = opened.current === "" && ed.isNew && (ed.name !== "" || ed.items.length > 0);
    if (some || kept.current) keepTyped(some ? typing : null);
    kept.current = some;
  }, [typing, ed.isNew, at]); // eslint-disable-line react-hooks/exhaustive-deps
  // back on the lists the address names no list any more, so the same one can be asked for again
  useEffect(() => { if (at === null && (p.list || p.new)) router.setParams({ list: undefined, new: undefined }); }, [at, p.list, p.new]);
  const close = () => setAt(null), [had, setHad] = useState(false), [saving, setSaving] = useState<string | null>(null);
  useBackCloses(at !== null, close);
  // a save gives a new list its name; a deleted one leaves its editor
  if (saving !== null && (ed.save.kind === "error" || (ed.save.kind !== "saving" && ed.sel === saving))) { setSaving(null); if (at !== null && ed.save.kind !== "error") setAt(saving); }
  if (ed.cur && !had) setHad(true);
  if (!ed.cur && had && ed.isNew) { setHad(false); if (at) setAt(null); }
  // a late answer opens the list only when the owner still looks at the themes
  const pick = usePick(useWhileOpen((nm: string) => { if (at === null && tab === "themes") { setAt(nm); setTab("lists"); } }));
  const refresh = () => qc.invalidateQueries({ queryKey: ["tickerLists"] });
  if (at !== null) return <Screen key="edit" testID="list-edit" onRefresh={refresh}><Editor ed={ed} name={at} onBack={close} onSave={() => { setSaving(ed.name.trim()); void ed.saveList(); }} /></Screen>;
  return (
    <Screen key="lists" testID="lists" onRefresh={refresh} footer={tab === "themes" && pick.keys.length ? <ThemeSave pick={pick} /> : undefined}>
      <RulesHead at="lists" />
      <UnderTabs label="Lists" items={[["lists", "My lists"], ["themes", "Themes"]] as const} value={tab} onChange={setTab} />
      {tab === "lists" ? <MyLists ed={ed} open={setAt} /> : <><Note>{THEMES_INTRO}</Note><ThemeGrid pick={pick} preview /></>}
      <Note>{LISTS_INTRO}</Note>
    </Screen>
  );
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const NotRead = ({ ed }: { ed: ListEditor }) => <StateCard icon="warn" tone="amber" title="Couldn't load your saved lists" action={<Btn label="Try again" onPress={() => { void ed.lists.refetch(); }} />}>{rpcErrorText(ed.lists.error)}</StateCard>;
/** New list, then each saved list as a row that opens its editor. */
function MyLists({ ed, open }: { ed: ListEditor; open: (name: string) => void }) {
  const t = useTheme(), [filters, setFilters] = useState(false), missing = ed.lists.isError && isMissingFunction(ed.lists.error);
  return (
    <>
      <Button full primary label="New list" icon={<Icon d="plus" size={18} color={t.c.onMain} />} onPress={() => open("")} />
      <SectionHead count={ed.saved.length ? String(ed.saved.length) : undefined}>My lists</SectionHead>
      {ed.lists.isPending ? <ListLoading rows={2} label="Loading your lists" />
        : missing ? <StateCard title="Saved lists are not ready yet">{"Saved lists need a database update that isn't applied yet. You can still check tickers and use them."}</StateCard>
        : ed.lists.isError && !ed.saved.length ? <NotRead ed={ed} />
        : !ed.saved.length ? <StateCard title="No lists yet">{`Your own tickers. A rule may buy only from the list it picks. Type a stock and ${NAME} checks it.`}</StateCard>
        : <ListCard label="Saved lists">{ed.saved.map((l) => {
          const syms = savedSymbols(l), look = groupLook("", syms), h = t.hue(look.hue), used = ed.usedBy(l.name), meta = `${plural(syms.length, "stock")} · ${fitShort(syms)}`;
          return <ListRow key={l.name} title={l.name} label={`${l.name}. ${[meta, used].filter(Boolean).join(" · ")}`} hint={syms.join(", ")} onPress={() => open(l.name)}
            lead={<View style={{ width: 36, height: 36, borderRadius: t.radius.input, borderWidth: 1, borderColor: h.hl, backgroundColor: h.ht, alignItems: "center", justifyContent: "center" }}><HueIcon name={look.icon} size={20} color={h.h} /></View>}
            sub={<View style={{ gap: t.space[1] }}><T size="cap" tone="text2">{meta}</T>{used && <T size="cap">{used}</T>}{syms.length > 0 && <TileStack symbols={syms} />}</View>} />;
        })}</ListCard>}
      <ListCard label="Safety filters"><ListRow icon={VIEW_ICON.lock} tone="green" title="Safety filters always on" sub="Tradable, enough volume, $5 or more" onPress={() => setFilters(true)} /></ListCard>
      <Sheet open={filters} onClose={() => setFilters(false)} title="Safety filters always on"><T>{FILTERS_ON}</T></Sheet>
    </>
  );
}

/** One list's editor. `name`: the list that was opened, "" for a new one. */
function Editor({ ed, name, onBack, onSave }: { ed: ListEditor; name: string; onBack: () => void; onSave: () => void }) {
  const t = useTheme(), still = useStill(), field = useField(), { t: n } = ed, [about, setAbout] = useState<string | null>(null);
  const blocker = saveBlocker(ed.name, ed.items), canSave = !blocker && !ed.same && ed.save.kind !== "saving", missing = ed.lists.isError && isMissingFunction(ed.lists.error);
  const saveNote = ed.save.kind === "error" ? ed.save.text : ed.save.kind === "saved" ? (ed.same ? "Saved. Refused tickers were left out." : "Saved.") : ed.same ? "Saved lists stay here for next time."
    : blocker ?? (n.refused.length ? `Saves the ${n.accepted.length} accepted. Refused tickers are left out.` : `Saves ${plural(n.accepted.length, "ticker")}.`);
  const have = new Set(ed.items.map((i) => i.symbol)), q = ed.draft.trim(), hits = q.length >= 2 && !n.full && !/[,;|]/.test(q) ? searchCompanies(q, 6).filter((h) => !have.has(h.symbol)) : [];
  // each check and its answer is said once
  const states = ed.items.map((i) => `${i.symbol}:${i.state}`).join(), heard = useRef(states);
  useEffect(() => { if (states === heard.current) return; const old = new Set(heard.current.split(",")); heard.current = states; say(checkWords(ed.items.filter((i) => !old.has(`${i.symbol}:${i.state}`)))); }, [states, ed.items]);
  const hue = t.hue(n.total ? hueOf([...have]) : "from"), tint = n.total ? hue : { h: t.c.text, ht: t.c.surface, hl: t.c.line }, busy = ed.del.kind === "busy";
  const usedBy = ed.cur ? ed.usedBy(ed.cur.name) : null, bad = ed.items.filter((i) => i.state !== "accepted"), good = ed.items.filter((i) => i.state === "accepted"), accepted = good.map((i) => i.symbol), never = outside(accepted);
  const wait = !!name && ed.cur?.name !== name && ed.landed === null, back = (words?: string) => <Back label="My lists" onPress={onBack}>{words && <T size="xl" accessibilityRole="header">{words}</T>}</Back>;
  if (wait && ed.lists.isPending) return <>{back()}<ListLoading rows={4} label="Loading your lists" /></>;
  if (wait && ed.lists.isError && !missing && !ed.saved.some((l) => l.name === name)) return <>{back(name)}<NotRead ed={ed} /></>;
  if (wait && !ed.saved.some((l) => l.name === name)) return <>{back(name)}<StateCard title="This list is not saved here">It may have been renamed or deleted.</StateCard></>;
  return (
    <View style={{ gap: t.space[4] }}>
      {back(ed.isNew ? "New list" : ed.cur?.name ?? ed.name)}
      {missing && <Note>{"Saved lists need a database update that isn't applied yet. You can still check tickers and use them."}</Note>}
      {ed.lists.isError && !missing && <Alert>{`Couldn't load your saved lists: ${rpcErrorText(ed.lists.error)}`}</Alert>}
      <View style={{ gap: t.space[4], padding: t.space[4], borderRadius: 20, borderWidth: 1, borderColor: tint.hl, backgroundColor: t.c.surface }}>
        <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", alignItems: "baseline", columnGap: t.space[3] }}><T size="sm" weight="600" accessibilityRole="header">{ed.isNew ? "Not saved yet" : "Its stocks"}</T><T size="cap" weight="600" style={{ color: n.full ? t.c.warnText : n.total ? hue.h : t.c.text2 }}>{`${n.total} of ${MAX_TICKERS} tickers`}</T></View>
        <View style={{ height: 5, borderRadius: 3, backgroundColor: t.c.lineStrong, overflow: "hidden" }}><View style={{ height: 5, width: `${Math.min(1, n.total / MAX_TICKERS) * 100}%`, backgroundColor: tint.h }} /></View>
        <View style={{ gap: t.space[2] }}><Label>List name</Label><TextInput {...field} accessibilityLabel="List name" value={ed.name} maxLength={MAX_NAME} placeholder="e.g. AI infrastructure" autoComplete="off" onChangeText={ed.setName} style={[field.style, { borderRadius: t.radius.pill }]} /></View>
        {usedBy && <Note>{`${usedBy}. ${LIST_EDIT_NOTE}`}</Note>}
        <View style={{ gap: t.space[2] }}>
          <Label>Add stocks</Label>
          <TextInput {...field} accessibilityLabel="Add stocks" value={ed.draft} editable={!n.full} autoCapitalize="none" autoComplete="off" autoCorrect={false} spellCheck={false} returnKeyType="done" submitBehavior="submit" onSubmitEditing={ed.commit}
            placeholder={n.full ? `Full: ${MAX_TICKERS} tickers` : "A company or ticker, or paste: NVDA, PLTR"} onChangeText={ed.setDraft} style={[field.style, { borderRadius: t.radius.pill }]} />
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
        <Note>{!n.total ? "Nothing added yet" : `${n.accepted.length} accepted${n.refused.length ? ` · ${n.refused.length} refused` : ""}${n.checking.length ? ` · ${n.checking.length} checking` : ` · ${fitLine(accepted)}`}`}</Note>
        {never.length > 0 && <Note tone="amber" accessibilityLiveRegion="polite">{outsideWords(never)}</Note>}
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[3] }}>
          <Button primary={canSave} label={ed.save.kind === "saving" ? "Saving…" : ed.same ? "Saved" : ed.cur ? "Save changes" : "Save list"} disabled={!canSave} onPress={onSave} />
          <Note tone={ed.save.kind === "error" ? "down" : "text2"} accessibilityLiveRegion="polite" style={{ flexGrow: 1, flexShrink: 1, flexBasis: 160 }}>{saveNote}</Note>
        </View>
        {ed.cur && !ed.deleteMissing() && <Button kind="link" label="Delete list" onPress={ed.askDelete} />}
        {ed.save.kind === "saved" && ed.cur && !outside(savedSymbols(ed.cur)).length && (savedSymbols(ed.cur).length >= LIST_MIN ? <Button primary go label="Use in a new rule" onPress={() => go(listAsNewRule(ed.cur!.name))} /> : <Note>{`Too small for a rule yet: add ${LIST_MIN - savedSymbols(ed.cur).length} more.`}</Note>)}
        {ed.cur && historySymbols(ed.cur).some((s) => !outside([s]).length) && <History symbols={historySymbols(ed.cur).filter((s) => !outside([s]).length)} asked={ed.asked} />}
        {ed.cur && ed.deleteMissing() && <Note>{"Deleting a list needs a database update that isn't applied yet. The list stays saved."}</Note>}
        {ed.del.kind === "error" && <Alert>{ed.del.text}</Alert>}
      </View>
      <View accessible style={{ flexDirection: "row", gap: t.space[3], borderTopWidth: 1, borderTopColor: t.c.line, paddingTop: t.space[4] }}><HueIcon name="lock" size={16} color={t.c.up} /><Note style={{ flex: 1 }}><T size="sm" weight="600">Safety filters always on.</T>{` ${FILTERS_ON}`}</Note></View>

      <Sheet hold="half" open={about !== null} onClose={() => setAbout(null)} title={about ?? ""}>{about && <>{companyName(about) !== about && <T tone="text2">{companyName(about)}</T>}<StockSummary symbol={about} /></>}</Sheet>
      <Sheet open={!!ed.cur && (ed.del.kind === "confirm" || busy)} onClose={ed.cancelDelete} title="Delete list" busy={busy}>
        <T>{`Delete “${ed.cur?.name ?? ""}”? A rule already frozen for its test keeps its own copy.`}</T>
        <Button full label="Keep it" onPress={ed.cancelDelete} /><Button full kind="danger" label={busy ? "Deleting…" : "Delete"} disabled={busy} onPress={() => void ed.deleteList()} />
      </Sheet>
    </View>
  );
}
function Remove({ i, ed, colour }: { i: Item; ed: ListEditor; colour?: string }) {
  const t = useTheme();
  return <Press onPress={() => { buzz("tick"); ed.drop(i.symbol); }} accessibilityLabel={`Remove ${i.symbol}`} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}><Icon d="close" size={18} color={colour ?? t.c.text2} /></Press>;
}
/** A ticker that is being checked, waits for the checker, or was refused: a row, so its reason is read whole. */
function WaitRow({ i, ed }: { i: Item; ed: ListEditor }) {
  const t = useTheme(), slow = i.state === "slow", busy = i.state === "checking", why = slow ? "Waiting for the checker" : i.state === "error" ? `Not checked · ${i.reason ?? ""}` : `Refused · ${i.reason ?? ""}`;
  const [line, ink] = busy ? [t.c.lineStrong, t.c.text2] : slow ? [t.c.warnLine, t.c.warnText] : [t.c.lossLine, t.c.down];
  return (
    <View style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", maxWidth: "100%", gap: t.space[2], minHeight: t.size.tap, paddingLeft: t.space[3], borderRadius: t.radius.row, borderWidth: 1, borderStyle: busy ? "dashed" : "solid", borderColor: line, backgroundColor: t.c.surface }}>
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
      {offer.length > 0 && <View style={{ gap: t.space[2], padding: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.warnLine, backgroundColor: t.c.surface }}><T size="sm" weight="600">{QUESTION}</T><Note>{`${listWords(offer)} ${offer.length === 1 ? "has" : "have"} no price history in ${NAME} yet. ${WHEN}`}</Note>
        <View style={{ flexDirection: "row", gap: t.space[2] }}><Btn primary label={busy ? "Asking…" : "Yes"} disabled={busy} onPress={() => void request(offer)} /><Btn label="Not now" disabled={busy} onPress={settle} /></View></View>}
      {err && <Alert>{err}</Alert>}
      {q.data.filter((i) => !i.inIndex).map((i) => { const w = historyWords(i); return (
        <View key={i.symbol} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[2] }}><T size="sm" accessibilityLabel={`${i.symbol}: ${w.label}${w.detail ? `, ${w.detail}` : ""}`}><T size="sm" weight="600">{i.symbol}</T><T size="sm" tone={i.status === "failed" ? "down" : i.status === "ready" ? "text" : "text2"}>{` ${w.label}`}</T>{w.detail ? <T size="sm" tone="text2">{` · ${w.detail}`}</T> : null}</T>
          {i.status === "failed" && <Button kind="link" label="Ask again" accessibilityLabel={`Ask again for the history of ${i.symbol}`} disabled={busy} onPress={() => void request([i.symbol])} />}</View>); })}
      {!offer.length && none.length > 0 && <Button kind="link" label={`Download history for ${listWords(none)}`} onPress={() => setLater(true)} />}
    </View>
  );
}
