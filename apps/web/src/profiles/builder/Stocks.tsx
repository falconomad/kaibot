// Step 1, Which stocks: all or some sectors, one of the owner's lists, or a new list made here. The list editor is the one
// of Stock lists (pages/MyLists.tsx useListEditor), so every ticker goes through the same check and a list is the same list
// everywhere.
import { useId, useState, type ReactNode } from "react";
import { StockBadge } from "../../components/StockBadge";
import { MAX_NAME, MAX_TICKERS } from "../../lib/tickers";
import { SOON } from "../custom/controls";
import { Icon } from "../custom/icons";
import { SectorBubbles } from "../custom/Bubbles";
import { SECTOR_SYMBOLS, SECTOR_WORDS, pickedSectors, sectorName, stocksWord } from "../custom/universe";
import { ICONS } from "./model";
import { Card, Picks, StockRow, Tiles, companyWord, type B } from "./Parts";
import { NOTHING_FOUND, found, useNewList, useStocks, type Way } from "./useStocks";

/** A search over the companies that ship with the app; anything shaped like a ticker is offered as typed. */
export function StockSearch({ label, have, add, word = "Add", done = "Added", children }: { label: string; have: string[]; add: (s: string) => void; word?: string; done?: string; children?: ReactNode }) {
  const id = useId();
  const [q, setQ] = useState("");
  const t = q.trim(), rows = found(q);
  return (
    <div className="bld-search">
      <label htmlFor={id}><b>{label}</b></label>
      <span className="bld-search-in"><Icon d={ICONS.search} size={20} /><input id={id} type="text" value={q} placeholder="Apple, AAPL…" autoComplete="off" spellCheck={false} onChange={(e) => setQ(e.currentTarget.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && rows[0]) { e.preventDefault(); if (!have.includes(rows[0])) add(rows[0]); setQ(""); } }} /></span>
      {t ? <ul className="bld-stocks" aria-label="Found">{rows.map((s) => <StockRow key={s} s={s} end={<button type="button" aria-label={`${have.includes(s) ? done : word} ${s}`} disabled={have.includes(s)} onClick={() => add(s)}>{have.includes(s) ? done : word}</button>} />)}
        {!rows.length && <li className="muted bld-cap">{NOTHING_FOUND}</li>}</ul> : children}
    </div>
  );
}

export function StocksStep({ b }: { b: B }) {
  const st = useStocks(b, b.wide ? 18 : 12), { u, ways, way, n, sector, editing } = st, [never, setNever] = useState(false);
  const wayCard = <Picks name="Where the stocks come from" value={way} onPick={(v) => st.pick(v as Way)} options={st.options} />;
  const neverCard = (
    <Card>
      <div className="bld-line"><span className="bld-words"><b>Never buy these</b><span className="muted">Left out whatever the rule says</span></span>
        <button type="button" disabled={!ways.exclude || b.busy} aria-expanded={never} onClick={() => setNever(!never)}>{never ? "Done" : "Add"}</button></div>
      {!ways.exclude && <p className="cp-soon">{SOON}</p>}
      {never && <StockSearch label="Leave out a stock or company" have={u.exclude} add={st.leave} word="Leave out" done="Left out" />}
      {u.exclude.length > 0 ? <Tiles name="Never bought" verb="Put back" symbols={u.exclude} disabled={b.busy} remove={st.putBack} /> : !never && <p className="muted bld-cap">Nothing left out.</p>}
    </Card>
  );
  const sectorCards = (
    <>
      <Card title="Sectors">
        <div className={ways.sectors ? undefined : "bld-soon"} inert={!ways.sectors || undefined}>
          <SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} disabled={!ways.sectors || b.busy} onTap={st.tap} />
        </div>
        <p className="muted bld-cap bld-mid" role="status">{st.sectorsSay}</p>
      </Card>
      <Card title={`In ${sectorName(sector)}`} sub="Tap a stock to leave it out.">
        <label className="bld-pickone"><span className="sr-only">Which sector's stocks</span><select value={sector} onChange={(e) => st.look(e.currentTarget.value)}>{SECTOR_WORDS.map(([c, w]) => <option key={c} value={c}>{w}</option>)}</select></label>
        <ul className="bld-wall">{st.shown.map((s) => <li key={s}><button type="button" className="bld-logo" title={companyWord(s)} aria-label={`Leave out ${s}`} disabled={!ways.exclude || b.busy} onClick={() => st.leave(s)}><StockBadge symbol={s} size={40} /></button></li>)}</ul>
        {st.more > 0 && <button type="button" onClick={st.showAll}>Show the other {st.more}</button>}
      </Card>
    </>
  );
  const listCard = (
    <Card title="My lists" sub="A rule keeps the stocks its list had when it was saved. Save the rule again to take over changes.">
      {b.lists.length ? <ul className="bld-lists">{b.lists.map((l) => { const on = u.mode === "list" && u.listId === l.id; return (
        <li key={l.id}><button type="button" className="bld-listpick" aria-pressed={on} disabled={b.busy} onClick={() => st.use(l.id)}>{on ? <Tick2 /> : <span className="bld-ring" aria-hidden="true" />}<span className="bld-words"><b>{l.name}</b><span className="muted num">{stocksWord(l.size)}</span></span></button>
          <button type="button" aria-label={`Edit ${l.name}`} disabled={b.busy} onClick={() => st.change(l.name)}>Edit</button></li>); })}</ul>
        : <p className="muted">{st.listsSay}</p>}
      {b.listsState === "ready" && !b.lists.length && <button type="button" onClick={() => st.pick("new")}>Make a new list</button>}
    </Card>
  );
  const pickedCard = <Card title="Picked one by one"><Tiles name="Picked stocks" symbols={u.picked} disabled={b.busy} remove={st.unpick} /></Card>;

  return (
    <>
      {!editing && <p className="bld-big num" role="status">{st.known ? <><b>{n}</b> {n === 1 ? "stock" : "stocks"}</> : <b>Pick a list</b>}</p>}
      <div className="bld-cols"><div>{wayCard}{!editing && neverCard}</div><div>{editing ? <NewList key={st.edit ?? "new"} b={b} name={st.edit} onSaved={(x) => void st.saved(x)} /> : way === "list" ? listCard : way === "picked" ? pickedCard : sectorCards}</div></div>
    </>
  );
}
const Tick2 = () => <span className="bld-tick" aria-hidden="true"><Icon d={ICONS.check} size={15} /></span>;

function NewList({ b, name, onSaved }: { b: B; name: string | null; onSaved: (name: string) => void }) {
  const l = useNewList(b, name, onSaved), { ed, have, why, busy } = l, id = useId();
  const [more, setMore] = useState<"sector" | "paste" | null>(null);
  const [text, setText] = useState("");
  const mine = (
    <Card title={name === null ? "Your new list" : "Change this list"} sub={name === null ? undefined : "A saved rule takes the change over when you save it again."}>
      <label htmlFor={id} className="bld-lab">List name</label>
      <input id={id} type="text" value={ed.name} maxLength={MAX_NAME} placeholder="Steady growers" autoComplete="off" disabled={name !== null} onChange={(e) => ed.setName(e.currentTarget.value)} />
      <b className="num" role="status">{l.count}</b>
      {have.length > 0 && <Tiles name="In this list" symbols={have} remove={ed.drop} note={l.note} />}
      {l.bad.map((i) => <p key={i.symbol} className="cp-err">{i.symbol}: {i.reason ?? "not found"}</p>)}
      {ed.msg && <p className="muted bld-cap">{ed.msg}</p>}
      <p className="muted bld-cap">At least 5 S&P 500 stocks are needed, at most {MAX_TICKERS} in all. Tap a logo to take it out.</p>
      <button type="button" className="primary" disabled={l.cannotSave} aria-describedby={why ? `${id}-w` : undefined} onClick={() => void ed.saveList()}>{busy ? "Saving…" : "Save list and use it"}</button>
      {why && have.length > 0 && <p id={`${id}-w`} className="muted bld-cap">{why}</p>}
      {ed.save.kind === "error" && <p className="cp-err" role="alert">{ed.save.text}</p>}
    </Card>
  );
  const add = (
    <Card>
      <StockSearch label="Search a stock or company" have={have} add={ed.addSymbol}>
        <b className="bld-cap">Goes well with your list</b>
        <ul className="bld-stocks">{l.ideas.map((s) => <StockRow key={s} s={s} end={<button type="button" aria-label={`Add ${s}`} disabled={ed.t.full} onClick={() => ed.addSymbol(s)}>Add</button>} />)}</ul>
      </StockSearch>
      <div className="bld-btns"><button type="button" aria-expanded={more === "sector"} onClick={() => setMore(more === "sector" ? null : "sector")}>Add a whole sector</button><button type="button" aria-expanded={more === "paste"} onClick={() => setMore(more === "paste" ? null : "paste")}>Paste tickers</button></div>
      {more === "sector" && <div className="bld-btns" role="group" aria-label="Sectors">{SECTOR_WORDS.map(([c, w]) => <button key={c} type="button" onClick={() => ed.addSymbol(SECTOR_SYMBOLS[c].join(" "))}>{w} <span className="num muted">{SECTOR_SYMBOLS[c].length}</span></button>)}</div>}
      {more === "paste" && <><label className="bld-lab" htmlFor={`${id}-p`}>Tickers, with spaces or commas</label><textarea id={`${id}-p`} className="bld-area" rows={3} value={text} onChange={(e) => setText(e.currentTarget.value)} />
        <button type="button" disabled={!text.trim()} onClick={() => { ed.addSymbol(text.toUpperCase()); setText(""); }}>Add these</button></>}
    </Card>
  );
  return <>{mine}{add}</>;
}
