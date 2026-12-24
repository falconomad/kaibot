// Step 1, Which stocks (the web's profiles/builder/Stocks.tsx; its state: useStocks.ts): all or some sectors, one of the
// owner's lists, or a new list made here.
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { ICONS } from "@kaibot/shared/profiles/builder/model";
import type { B } from "@kaibot/shared/profiles/builder/useBuilder";
import { NOTHING_FOUND, type Way, found, useNewList, useStocks } from "@kaibot/shared/profiles/builder/useStocks";
import { SOON } from "@kaibot/shared/profiles/custom/rowstate";
import { SECTOR_SYMBOLS, SECTOR_WORDS, pickedSectors, sectorName, stocksWord } from "@kaibot/shared/profiles/custom/universe";
import { MAX_NAME, MAX_TICKERS } from "@kaibot/shared/tickers";
import { SectorBubbles } from "../custom/pics";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { Cap, Card, Lined, Picks, Soon, StockRow, Tick, Tiles, Wall, Words } from "./Parts";

/** A search over the companies that ship with the app; anything shaped like a ticker is offered as typed. */
export function StockSearch({ label, have, add, word = "Add", done = "Added", children }: { label: string; have: string[]; add: (s: string) => void; word?: string; done?: string; children?: ReactNode }) {
  const t = useTheme(), [q, setQ] = useState(""), rows = found(q);
  return (
    <View style={{ gap: t.space[2] }}>
      <T weight="600" accessibilityElementsHidden importantForAccessibility="no">{label}</T>
      <View style={{ justifyContent: "center" }}>
        <Field hideLabel label={label} value={q} placeholder="Apple, AAPL…" onChangeText={setQ} autoCapitalize="none" autoCorrect={false} autoComplete="off" spellCheck={false} returnKeyType="done"
          onSubmitEditing={() => { if (rows[0]) { if (!have.includes(rows[0])) add(rows[0]); setQ(""); } }} style={{ paddingLeft: t.space[8] + t.space[3] }} />
        <View pointerEvents="none" style={{ position: "absolute", left: t.space[3] }}><Icon d={ICONS.search} size={20} /></View>
      </View>
      {q.trim() ? rows.length ? <Lined>{rows.map((s) => { const got = have.includes(s); return <StockRow key={s} s={s} end={<Button small label={got ? done : word} accessibilityLabel={`${got ? done : word} ${s}`} disabled={got} onPress={() => add(s)} />} />; })}</Lined> : <Cap live>{NOTHING_FOUND}</Cap> : children}
    </View>
  );
}

export function StocksStep({ b }: { b: B }) {
  const t = useTheme(), st = useStocks(b, 12), { u, ways, way, n, sector, editing } = st, [never, setNever] = useState(false), [pick, setPick] = useState(false);
  return (
    <>
      {!editing && <T size="xl" weight="400" accessibilityLiveRegion="polite">{st.known ? <><T size="xl" weight="700">{n}</T>{n === 1 ? " stock" : " stocks"}</> : <T size="xl" weight="700">Pick a list</T>}</T>}
      <Picks name="Where the stocks come from" value={way} onPick={(v) => st.pick(v as Way)} options={st.options} />
      {!editing && <Card>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><Words title="Never buy these" sub="Left out whatever the rule says" /><Button small text="md" label={never ? "Done" : "Add"} accessibilityLabel={never ? "Done leaving stocks out" : "Add a stock never to buy"} disabled={!ways.exclude || b.busy} onPress={() => setNever(!never)} /></View>
        {!ways.exclude && <Soon />}
        {never && <StockSearch label="Leave out a stock or company" have={u.exclude} add={st.leave} word="Leave out" done="Left out" />}
        {u.exclude.length > 0 ? <Tiles name="Never bought" verb="Put back" symbols={u.exclude} disabled={b.busy} remove={st.putBack} /> : !never && <Cap>Nothing left out.</Cap>}
      </Card>}
      {editing ? <NewList key={st.edit ?? "new"} b={b} name={st.edit} onSaved={(x) => { void st.saved(x); }} />
        : way === "list" ? <Card title="My lists" sub="A rule keeps the stocks its list had when it was saved. Save the rule again to take over changes.">
          {b.lists.length ? <Lined>{b.lists.map((l) => { const on = u.mode === "list" && u.listId === l.id; return (
            <View key={l.id} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 56 }}>
              <Press scale={0.99} disabled={b.busy} accessibilityRole="radio" accessibilityState={{ checked: on, selected: on, disabled: b.busy }} accessibilityLabel={`${l.name}, ${stocksWord(l.size)}`} onPress={() => { if (!on) buzz("tick"); st.use(l.id); }} style={{ flex: 1, flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 48 }}>
                {on ? <Tick /> : <View style={{ width: 24, height: 24, borderRadius: 12, borderWidth: 2, borderColor: t.c.control }} />}<Words title={l.name} sub={stocksWord(l.size)} /></Press>
              <Button small text="md" label="Edit" accessibilityLabel={`Edit ${l.name}`} disabled={b.busy} onPress={() => st.change(l.name)} />
            </View>); })}</Lined> : <T tone="text2">{st.listsSay}</T>}
          {b.listsState === "ready" && !b.lists.length && <Button full label="Make a new list" onPress={() => st.pick("new")} />}
        </Card>
        : way === "picked" ? <Card title="Picked one by one"><Tiles name="Picked stocks" symbols={u.picked} disabled={b.busy} remove={st.unpick} /></Card>
        : <>
          <Card title="Sectors">
            <SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} disabled={!ways.sectors || b.busy} onTap={st.tap} />
            <Cap mid live>{st.sectorsSay}</Cap>
          </Card>
          <Card title={`In ${sectorName(sector)}`} sub={ways.exclude ? "Tap a stock to leave it out." : `Leaving stocks out: ${SOON}.`}>
            <Press scale={0.99} onPress={() => setPick(true)} accessibilityLabel={`Which sector's stocks: ${sectorName(sector)}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.btn, paddingHorizontal: t.space[4], borderWidth: 1, borderColor: t.c.control, borderRadius: t.radius.input, backgroundColor: t.c.bg }}><T style={{ flex: 1 }}>{sectorName(sector)}</T><Icon d="chevronDown" size={18} /></Press>
            <Wall symbols={st.shown} disabled={!ways.exclude || b.busy} press={{ say: (s) => `Leave out ${s}`, go: st.leave }} />
            {st.more > 0 && <Button full label={`Show the other ${st.more}`} onPress={st.showAll} />}
          </Card>
        </>}
      <Sheet open={pick} onClose={() => setPick(false)} title="Which sector">
        <View accessibilityRole="radiogroup" accessibilityLabel="Which sector">{SECTOR_WORDS.map(([c, w]) => { const on = c === sector; return (
          <Press key={c} scale={0.99} accessibilityRole="radio" accessibilityLabel={w} accessibilityState={{ checked: on, selected: on }} onPress={() => { st.look(c); setPick(false); }} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.btn }}><T weight={on ? "600" : "400"} style={{ flex: 1 }}>{w}</T>{on && <Tick />}</Press>); })}</View>
      </Sheet>
    </>
  );
}

function NewList({ b, name, onSaved }: { b: B; name: string | null; onSaved: (name: string) => void }) {
  const t = useTheme(), l = useNewList(b, name, onSaved), { ed, have, why, busy } = l, [more, setMore] = useState<"sector" | "paste" | null>(null), [text, setText] = useState("");
  const wrap = { flexDirection: "row", flexWrap: "wrap", gap: t.space[2] } as const;
  return (
    <>
      <Card title={name === null ? "Your new list" : "Change this list"} sub={name === null ? undefined : "A saved rule takes the change over when you save it again."}>
        <Field label="List name" value={ed.name} maxLength={MAX_NAME} placeholder="Steady growers" autoComplete="off" editable={name === null} onChangeText={ed.setName} />
        <T weight="600" accessibilityLiveRegion="polite">{l.count}</T>
        {have.length > 0 && <Tiles name="In this list" symbols={have} remove={ed.drop} note={l.note} />}
        {l.bad.map((i) => <T key={i.symbol} size="cap" tone="down">{`${i.symbol}: ${i.reason ?? "not found"}`}</T>)}
        {ed.msg ? <Cap live>{ed.msg}</Cap> : null}
        <Cap>{`At least 5 S&P 500 stocks are needed, at most ${MAX_TICKERS} in all. Tap a logo to take it out.`}</Cap>
        <Button full primary label={busy ? "Saving…" : "Save list and use it"} busy={busy} disabled={l.cannotSave} hint={why ?? undefined} onPress={() => { void ed.saveList(); }} />
        {why && have.length > 0 ? <Cap>{why}</Cap> : null}
        {ed.save.kind === "error" && <T size="sm" tone="down" accessibilityRole="alert">{ed.save.text}</T>}
      </Card>
      <Card>
        <StockSearch label="Search a stock or company" have={have} add={ed.addSymbol}>
          <T size="cap" weight="600">Goes well with your list</T>
          <Lined>{l.ideas.map((s) => <StockRow key={s} s={s} end={<Button small text="md" label="Add" accessibilityLabel={`Add ${s}`} disabled={ed.t.full} onPress={() => ed.addSymbol(s)} />} />)}</Lined>
        </StockSearch>
        <View style={wrap}><Button small label="Add a whole sector" onPress={() => setMore(more === "sector" ? null : "sector")} /><Button small label="Paste tickers" onPress={() => setMore(more === "paste" ? null : "paste")} /></View>
        {more === "sector" && <View style={wrap}>{SECTOR_WORDS.map(([c, w]) => <Button key={c} small label={`${w} ${SECTOR_SYMBOLS[c].length}`} accessibilityLabel={`Add ${w}, ${stocksWord(SECTOR_SYMBOLS[c].length)}`} onPress={() => ed.addSymbol(SECTOR_SYMBOLS[c].join(" "))} />)}</View>}
        {more === "paste" && <><Field label="Tickers, with spaces or commas" value={text} onChangeText={setText} multiline autoCapitalize="characters" autoCorrect={false} spellCheck={false} style={{ minHeight: 88, paddingVertical: t.space[3], textAlignVertical: "top" }} />
          <Button full label="Add these" disabled={!text.trim()} onPress={() => { ed.addSymbol(text.toUpperCase()); setText(""); }} /></>}
      </Card>
    </>
  );
}
