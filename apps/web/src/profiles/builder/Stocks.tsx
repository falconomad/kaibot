// Step 1, Which stocks: all or some sectors, one of the owner's lists, or a new list made here. The list editor is the one
// of Stock lists (pages/MyLists.tsx useListEditor), so every ticker goes through the same check and a list is the same list
// everywhere.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type ReactNode } from "react";
import { StockBadge } from "../../components/StockBadge";
import { searchCompanies } from "../../lib/companies";
import { MAX_NAME, MAX_TICKERS, saveBlocker } from "../../lib/tickers";
import { useListEditor } from "../../pages/MyLists";
import { SOON } from "../custom/controls";
import { Icon } from "../custom/icons";
import { SectorBubbles } from "../custom/Bubbles";
import { MAX_EXCLUDE, SECTOR_SYMBOLS, SECTOR_WORDS, TICKER, count, fromSettings, pickedSectors, sectorName, stocksWord, tapSector, toSettings, waysOpen, type ListRef } from "../custom/universe";
import { ICONS } from "./model";
import { Card, Picks, StockRow, Tiles, companyWord, type B } from "./Parts";

type Way = "sectors" | "list" | "new" | "picked";
export const LISTS_KEY = ["profiles", "universe-lists"] as const;

/** A search over the companies that ship with the app; anything shaped like a ticker is offered as typed. */
export function StockSearch({ label, have, add, word = "Add", done = "Added", children }: { label: string; have: string[]; add: (s: string) => void; word?: string; done?: string; children?: ReactNode }) {
  const id = useId();
  const [q, setQ] = useState("");
  const t = q.trim(), hits = t ? searchCompanies(t, 6).map((h) => h.symbol) : [], typed = t.toUpperCase();
  const rows = t && TICKER.test(typed) && !hits.includes(typed) ? [...hits, typed] : hits;
  return (
    <div className="bld-search">
      <label htmlFor={id}><b>{label}</b></label>
      <span className="bld-search-in"><Icon d={ICONS.search} size={20} /><input id={id} type="text" value={q} placeholder="Apple, AAPL…" autoComplete="off" spellCheck={false} onChange={(e) => setQ(e.currentTarget.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && rows[0]) { e.preventDefault(); if (!have.includes(rows[0])) add(rows[0]); setQ(""); } }} /></span>
      {t ? <ul className="bld-stocks" aria-label="Found">{rows.map((s) => <StockRow key={s} s={s} end={<button type="button" aria-label={`${have.includes(s) ? done : word} ${s}`} disabled={have.includes(s)} onClick={() => add(s)}>{have.includes(s) ? done : word}</button>} />)}
        {!rows.length && <li className="muted bld-cap">Nothing found. Type a US ticker, for example PLTR.</li>}</ul> : children}
    </div>
  );
}

export function StocksStep({ b }: { b: B }) {
  const u = fromSettings(b.c.eff), ways = waysOpen(b.caps), qc = useQueryClient();
  const [way, setWay] = useState<Way>(u.mode === "list" ? "list" : u.mode === "picked" ? "picked" : "sectors");
  const [sector, setSector] = useState("XLK");
  const [all, setAll] = useState(false);
  const [never, setNever] = useState(false);
  const [edit, setEdit] = useState<string | null>(null);
  const put = (x: typeof u) => b.c.setMany(toSettings(x));
  const n = count(u, b.lists), known = u.mode !== "list" || b.lists.some((l) => l.id === u.listId);
  const pick = (w: Way) => {
    setWay(w); setEdit(null);
    if (w === "sectors" && (u.mode === "list" || u.mode === "picked")) put({ ...u, mode: "sp500", sectors: [] });
    if (w === "list" && u.mode !== "list" && b.lists.length) put({ ...u, mode: "list", listId: b.lists[0].id });
  };
  const saved = async (name: string) => {
    await qc.invalidateQueries({ queryKey: LISTS_KEY });
    const mine = (qc.getQueryData(LISTS_KEY) as ListRef[] | undefined)?.find((l) => l.name === name);
    if (mine && ways.list) put({ ...u, mode: "list", listId: mine.id });
    setWay("list"); setEdit(null);
  };
  const inSector = (SECTOR_SYMBOLS[sector] ?? []).filter((s) => !u.exclude.includes(s)), shown = all ? inSector : inSector.slice(0, b.wide ? 18 : 12);
  const leave = (s: string) => { if (!u.exclude.includes(s) && u.exclude.length < MAX_EXCLUDE) put({ ...u, exclude: [...u.exclude, s] }); };
  const outWords = SECTOR_WORDS.filter(([c]) => !pickedSectors(u).includes(c)).map(([, w]) => w);
  const editing = way === "new" || edit !== null;

  const wayCard = <Picks name="Where the stocks come from" value={way} onPick={(v) => pick(v as Way)} options={[
    { value: "sectors", icon: ICONS.stocks, title: "All or some sectors", sub: "The S&P 500, or the parts you tap", disabled: b.busy },
    { value: "list", icon: ICONS.list, title: "One of my lists", sub: b.listsState === "ready" ? `${b.lists.length} saved` : b.listsState === "failed" ? "Your lists could not be read" : "Reading your lists…", disabled: b.busy, soon: !ways.list },
    { value: "new", icon: ICONS.plus, title: "Make a new list", sub: "Search and add stocks here", disabled: b.busy, soon: !ways.list },
    ...(u.mode === "picked" ? [{ value: "picked", icon: ICONS.check, title: "Stocks picked one by one", sub: stocksWord(u.picked.length), disabled: b.busy }] : []),
  ]} />;
  const neverCard = (
    <Card>
      <div className="bld-line"><span className="bld-words"><b>Never buy these</b><span className="muted">Left out whatever the rule says</span></span>
        <button type="button" disabled={!ways.exclude || b.busy} aria-expanded={never} onClick={() => setNever(!never)}>{never ? "Done" : "Add"}</button></div>
      {!ways.exclude && <p className="cp-soon">{SOON}</p>}
      {never && <StockSearch label="Leave out a stock or company" have={u.exclude} add={leave} word="Leave out" done="Left out" />}
      {u.exclude.length > 0 ? <Tiles name="Never bought" verb="Put back" symbols={u.exclude} disabled={b.busy} remove={(s) => put({ ...u, exclude: u.exclude.filter((x) => x !== s) })} /> : !never && <p className="muted bld-cap">Nothing left out.</p>}
    </Card>
  );
  const sectorCards = (
    <>
      <Card title="Sectors">
        <div className={ways.sectors ? undefined : "bld-soon"} inert={!ways.sectors || undefined}>
          <SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} disabled={!ways.sectors || b.busy} onTap={(c) => { put(tapSector(u, c)); if (!pickedSectors(u).includes(c)) setSector(c); }} />
        </div>
        <p className="muted bld-cap bld-mid" role="status">{!ways.sectors ? `Sectors: ${SOON}.` : n === 0 ? "Pick at least one sector." : outWords.length ? `Tap a sector to take it out or put it back. Out: ${outWords.length > 4 ? `${outWords.length} sectors` : outWords.join(", ")}.` : "Tap a sector to take it out or put it back."}</p>
      </Card>
      <Card title={`In ${sectorName(sector)}`} sub="Tap a stock to leave it out.">
        <label className="bld-pickone"><span className="sr-only">Which sector's stocks</span><select value={sector} onChange={(e) => { setSector(e.currentTarget.value); setAll(false); }}>{SECTOR_WORDS.map(([c, w]) => <option key={c} value={c}>{w}</option>)}</select></label>
        <ul className="bld-wall">{shown.map((s) => <li key={s}><button type="button" className="bld-logo" title={companyWord(s)} aria-label={`Leave out ${s}`} disabled={!ways.exclude || b.busy} onClick={() => leave(s)}><StockBadge symbol={s} size={40} /></button></li>)}</ul>
        {inSector.length > shown.length && <button type="button" onClick={() => setAll(true)}>Show the other {inSector.length - shown.length}</button>}
      </Card>
    </>
  );
  const listCard = (
    <Card title="My lists" sub="A rule keeps the stocks its list had when it was saved. Save the rule again to take over changes.">
      {b.lists.length ? <ul className="bld-lists">{b.lists.map((l) => { const on = u.mode === "list" && u.listId === l.id; return (
        <li key={l.id}><button type="button" className="bld-listpick" aria-pressed={on} disabled={b.busy} onClick={() => put({ ...u, mode: "list", listId: l.id })}>{on ? <Tick2 /> : <span className="bld-ring" aria-hidden="true" />}<span className="bld-words"><b>{l.name}</b><span className="muted num">{stocksWord(l.size)}</span></span></button>
          <button type="button" aria-label={`Edit ${l.name}`} disabled={b.busy} onClick={() => setEdit(l.name)}>Edit</button></li>); })}</ul>
        : <p className="muted">{b.listsState === "failed" ? "Your lists could not be read. Try again in a moment." : b.listsState === "loading" ? "Reading your lists…" : "No lists yet. Make one here."}</p>}
      {b.listsState === "ready" && !b.lists.length && <button type="button" onClick={() => setWay("new")}>Make a new list</button>}
    </Card>
  );
  const pickedCard = <Card title="Picked one by one"><Tiles name="Picked stocks" symbols={u.picked} disabled={b.busy} remove={(s) => put({ ...u, picked: u.picked.filter((x) => x !== s) })} /></Card>;

  return (
    <>
      {!editing && <p className="bld-big num" role="status">{known ? <><b>{n}</b> {n === 1 ? "stock" : "stocks"}</> : <b>Pick a list</b>}</p>}
      <div className="bld-cols"><div>{wayCard}{!editing && neverCard}</div><div>{editing ? <NewList key={edit ?? "new"} name={edit} onSaved={(x) => void saved(x)} /> : way === "list" ? listCard : way === "picked" ? pickedCard : sectorCards}</div></div>
    </>
  );
}
const Tick2 = () => <span className="bld-tick" aria-hidden="true"><Icon d={ICONS.check} size={15} /></span>;

/** Large companies from the sectors already in the list, so the next ones are a tap away. */
export function goesWith(have: string[]): string[] {
  const mine = Object.values(SECTOR_SYMBOLS).filter((xs) => xs.some((s) => have.includes(s))), known = "MSFT NVDA AAPL AMZN GOOGL AVGO V MA COST WMT KO PG MCD HD JPM LLY UNH JNJ CRM TXN CAT GE XOM NEE LIN".split(" ");
  const near = known.filter((s) => mine.some((xs) => xs.includes(s))), rest = known.filter((s) => !near.includes(s));
  return [...near, ...rest].filter((s) => !have.includes(s)).slice(0, 6);
}

function NewList({ name, onSaved }: { name: string | null; onSaved: (name: string) => void }) {
  const ed = useListEditor(), id = useId();
  const [more, setMore] = useState<"sector" | "paste" | null>(null);
  const [text, setText] = useState("");
  const loaded = name === null || ed.cur?.name === name;
  const old = name === null ? null : ed.saved.find((l) => l.name === name) ?? null;
  useEffect(() => { if (old && !loaded) ed.pick(old); }, [old, loaded]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (ed.save.kind === "saved") onSaved(ed.name.trim()); }, [ed.save.kind]); // eslint-disable-line react-hooks/exhaustive-deps
  const have = ed.items.map((i) => i.symbol), why = saveBlocker(ed.name, ed.items), busy = ed.save.kind === "saving";
  const [near] = useState(() => goesWith([]));
  const ideas = have.length ? goesWith(have) : near;
  const bad = ed.items.filter((i) => i.state === "refused" || i.state === "error");
  const mine = (
    <Card title={name === null ? "Your new list" : "Change this list"} sub={name === null ? undefined : "A saved rule takes the change over when you save it again."}>
      <label htmlFor={id} className="bld-lab">List name</label>
      <input id={id} type="text" value={ed.name} maxLength={MAX_NAME} placeholder="Steady growers" autoComplete="off" disabled={name !== null} onChange={(e) => ed.setName(e.currentTarget.value)} />
      <b className="num" role="status">{stocksWord(ed.t.accepted.length)}{ed.t.checking.length ? `, checking ${ed.t.checking.length}` : ""}</b>
      {have.length > 0 && <Tiles name="In this list" symbols={have} remove={ed.drop} note={(s) => { const i = ed.items.find((x) => x.symbol === s); return i?.state === "checking" || i?.state === "slow" ? "being checked" : i?.state === "accepted" ? null : "not accepted"; }} />}
      {bad.map((i) => <p key={i.symbol} className="cp-err">{i.symbol}: {i.reason ?? "not found"}</p>)}
      {ed.msg && <p className="muted bld-cap">{ed.msg}</p>}
      <p className="muted bld-cap">At least 5 S&P 500 stocks are needed, at most {MAX_TICKERS} in all. Tap a logo to take it out.</p>
      <button type="button" className="primary" disabled={!!why || busy || !loaded} aria-describedby={why ? `${id}-w` : undefined} onClick={() => void ed.saveList()}>{busy ? "Saving…" : "Save list and use it"}</button>
      {why && have.length > 0 && <p id={`${id}-w`} className="muted bld-cap">{why}</p>}
      {ed.save.kind === "error" && <p className="cp-err" role="alert">{ed.save.text}</p>}
    </Card>
  );
  const add = (
    <Card>
      <StockSearch label="Search a stock or company" have={have} add={ed.addSymbol}>
        <b className="bld-cap">Goes well with your list</b>
        <ul className="bld-stocks">{ideas.map((s) => <StockRow key={s} s={s} end={<button type="button" aria-label={`Add ${s}`} disabled={ed.t.full} onClick={() => ed.addSymbol(s)}>Add</button>} />)}</ul>
      </StockSearch>
      <div className="bld-btns"><button type="button" aria-expanded={more === "sector"} onClick={() => setMore(more === "sector" ? null : "sector")}>Add a whole sector</button><button type="button" aria-expanded={more === "paste"} onClick={() => setMore(more === "paste" ? null : "paste")}>Paste tickers</button></div>
      {more === "sector" && <div className="bld-btns" role="group" aria-label="Sectors">{SECTOR_WORDS.map(([c, w]) => <button key={c} type="button" onClick={() => ed.addSymbol(SECTOR_SYMBOLS[c].join(" "))}>{w} <span className="num muted">{SECTOR_SYMBOLS[c].length}</span></button>)}</div>}
      {more === "paste" && <><label className="bld-lab" htmlFor={`${id}-p`}>Tickers, with spaces or commas</label><textarea id={`${id}-p`} className="bld-area" rows={3} value={text} onChange={(e) => setText(e.currentTarget.value)} />
        <button type="button" disabled={!text.trim()} onClick={() => { ed.addSymbol(text.toUpperCase()); setText(""); }}>Add these</button></>}
    </Card>
  );
  return <>{mine}{add}</>;
}
