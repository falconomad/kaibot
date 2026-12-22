// Which stocks (#1914, profiles_v1.md 3.7): a sheet with five tabs, S&P 500 · Sectors · My lists · Pick stocks ·
// Exclude, and a live count at the top. Its own chunk, loaded when opened. A picked stock goes through the same check as
// Stock lists (kb_check_ticker, then the checker on Vercel; lib/tickers.ts): only an accepted ticker can be added, a
// refused one shows the server's reason and is never saved. My lists are the owner's checked lists (kb_rules' list ids,
// kb_ticker_lists' members), edited in Stock lists, not here. Visuals are provisional until Design's INTERACTIONS.md;
// the state, the limits and the saved settings are universe.ts.
import { useId, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { Sheet } from "../../components/Sheet";
import { Toggle } from "./inputs";
import { StockBadge } from "../../components/StockBadge";
import { SectorBubbles } from "./Bubbles";
import { Icon, ICON } from "./icons";
import { SOON } from "./controls";
import { TABS, WALL, suggest, useUniverse, type UniTab } from "./useUniverse";
import { onTabKeys, tabProps } from "../../lib/a11y";
import { rpcErrorText } from "../../lib/tickers";
import { MY_LISTS } from "../../components/RuleListPick";
import {
  MAX_EXCLUDE, MAX_PICKED, pickedSectors, stocksWord, tapSector, type Universe, type Ways,
} from "./universe";

function Search({ label, onSubmit, error }: { label: string; onSubmit: (s: string) => void; error: string | null }) {
  const id = useId();
  const [t, setT] = useState("");
  const submit = () => { const s = t.trim().toUpperCase(); if (s) { onSubmit(s); setT(""); } };
  return (
    <div className="cp-search">
      <label htmlFor={id} className="cp-lab">{label}</label>
      <span className="cp-search-row">
        <input id={id} type="text" autoCapitalize="characters" autoComplete="off" spellCheck={false} value={t} placeholder="Ticker, for example NVDA"
          aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-e` : undefined}
          onChange={(e) => setT(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); submit(); } }} />
        <button type="button" onClick={submit}>Check</button>
      </span>
      {error && <span id={`${id}-e`} className="cp-err">{error}</span>}
    </div>
  );
}

/** A list's members as overlapping logo tiles, five and "+N" (INTERACTIONS.md: every visible ticker whole). */
function Stack({ symbols }: { symbols: string[] }) {
  const shown = symbols.length > 5 ? symbols.slice(0, 4) : symbols;
  return (
    <span className="cp-stack" aria-hidden="true">
      {shown.map((t) => <StockBadge key={t} symbol={t} size={38} />)}
      {symbols.length > shown.length && <b className="num">+{symbols.length - shown.length}</b>}
    </span>
  );
}

/** Picked or excluded stocks as tiles; each tile is a "Remove X" button. */
function Tray({ label: name, symbols, remove }: { label: string; symbols: string[]; remove: (t: string) => void }) {
  return (
    <ul className="cp-tray" aria-label={name}>
      {symbols.map((t) => (
        <li key={t}><button type="button" className="cp-tile" aria-label={`Remove ${t}`} onClick={() => remove(t)}>
          <StockBadge symbol={t} size={48} /><span className="cp-tile-x" aria-hidden="true"><Icon d={ICON.x} size={12} /></span>
        </button></li>
      ))}
    </ul>
  );
}

/** "Or tap one": a few large names as tiles, each a button. */
function Suggest({ label: verb, have, tap }: { label: string; have: string[]; tap: (t: string) => void }) {
  const list = suggest(have);
  if (!list.length) return null;
  return (
    <div className="cp-suggest">
      <span className="muted cp-sent">Or tap one</span>
      <span className="cp-suggest-row">{list.map((t) => <button key={t} type="button" className="cp-tile" aria-label={`${verb} ${t}`} onClick={() => tap(t)}><StockBadge symbol={t} size={40} /></button>)}</span>
    </div>
  );
}

export function UniversePicker({ open, value, ways, tab: first, onDone, onClose }: { open: boolean; value: Universe; ways: Ways; tab?: UniTab; onDone: (u: Universe) => void; onClose: () => void }) {
  const { u, setU, tab, go, typed, lists, L, chk, n, why, ex, shut, later, pick, ask, exclude } = useUniverse(open, value, ways, first);
  const id = useId();
  return (
    <Sheet open={open} onClose={onClose} title="Which stocks">
      <div className="cp-uni">
        <p className="cp-uni-count num" role="status" aria-live="polite"><b>{stocksWord(n)}</b></p>
        <div role="tablist" aria-label="Which stocks" className="cp-tabs" onKeyDown={(e: KeyboardEvent<HTMLElement>) => onTabKeys(e)}>
          {TABS.map((t) => (
            <button key={t} type="button" id={`${id}-t${t}`} aria-controls={`${id}-p`} {...tabProps(tab === t)} disabled={shut[t]} onClick={() => go(t)}>{t}</button>
          ))}
        </div>
        {later.length > 0 && <p className="muted cp-sent">{later.join(" and ")}: {SOON}.</p>}
        <div role="tabpanel" id={`${id}-p`} aria-labelledby={`${id}-t${tab}`} className="cp-uni-panel">
          {tab === "S&P 500" && (
            <div className="cp-uni-col">
              <div className="cp-row-head">
                <span className="cp-row-name"><b>The whole S&amp;P 500</b><span className="muted cp-sent">as it is each day</span></span>
                <Toggle name="The whole S&P 500" on={u.mode === "sp500"} disabled={!ways.sectors} onChange={(on) => setU((x) => (on ? { ...x, mode: "sp500" } : { ...x, mode: "sectors", sectors: [] }))} />
              </div>
              <div className={`cp-wall${u.mode === "sp500" ? "" : " dim"}`} aria-hidden="true">
                {WALL.map((t) => <span key={t} className={ex.has(t) ? "out" : undefined}><StockBadge symbol={t} size={36} /></span>)}
              </div>
            </div>
          )}
          {tab === "Sectors" && (
            <div className="cp-uni-col">
              <SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} onTap={(c) => setU((x) => tapSector(x, c))} />
              <p className="muted cp-sent">{u.mode === "sp500" ? "Tap a sector to take it out." : "Tap a sector to add it or take it out."}</p>
            </div>
          )}
          {tab === "My lists" && (
            lists.isPending ? <p className="muted">Reading your lists…</p>
              : lists.isError ? <p className="cp-err" role="alert">Your lists could not be read: {rpcErrorText(lists.error)}</p>
              : !L.length ? <p className="muted">No lists yet. Make one under <Link to={MY_LISTS}>Stock lists</Link>.</p>
              : (
                <div role="radiogroup" aria-label="My lists" className="cp-lists">
                  {L.map((l) => (
                    <button key={l.id} type="button" role="radio" aria-checked={u.mode === "list" && u.listId === l.id} className="cp-listrow"
                      onClick={() => setU((x) => ({ ...x, mode: "list", listId: l.id }))}>
                      <span className="cp-listrow-h"><b>{l.name}</b><span className="muted num">{stocksWord(l.size)}</span></span>
                      {l.symbols && <Stack symbols={l.symbols} />}
                    </button>
                  ))}
                </div>
              )
          )}
          {tab === "Pick stocks" && (
            <>
              <Search label="Find a stock" onSubmit={ask} error={typed} />
              <ul className="cp-results" aria-label="Checked stocks">
                {chk.items.map((i) => (
                  <li key={i.symbol} data-symbol={i.symbol}>
                    <b className="num">{i.symbol}</b>
                    {i.state === "checking" || i.state === "slow" ? <span className="muted">{i.state === "slow" ? "Waiting for the checker…" : "Checking…"}</span>
                      : i.state === "accepted" ? (u.mode === "picked" && u.picked.includes(i.symbol)
                        ? <span className="muted">Added</span>
                        : <button type="button" aria-label={`Add ${i.symbol}`} disabled={u.picked.length >= MAX_PICKED} onClick={() => pick(i.symbol)}>+ Add</button>)
                      : <span className="cp-err">{i.reason ?? "Not found"}</span>}
                  </li>
                ))}
              </ul>
              <b>{u.picked.length ? "Only these stocks" : "No stocks picked yet. Add one and the run buys only from your picks."}</b>
              <Tray label="Picked stocks" symbols={u.picked} remove={(t) => setU((x) => ({ ...x, picked: x.picked.filter((p) => p !== t) }))} />
              <Suggest label="Check" have={[...u.picked, ...chk.items.map((i) => i.symbol)]} tap={ask} />
              <p className="muted cp-sent">{u.picked.length} of {MAX_PICKED} picked.</p>
            </>
          )}
          {tab === "Exclude" && (
            <>
              <Search label="Never buy" onSubmit={exclude} error={typed} />
              <b>{u.exclude.length ? "Never buy these" : "Nothing left out yet"}</b>
              <Tray label="Excluded stocks" symbols={u.exclude} remove={(t) => setU((x) => ({ ...x, exclude: x.exclude.filter((p) => p !== t) }))} />
              <Suggest label="Leave out" have={u.exclude} tap={exclude} />
              {[...ex].length > 0 && <p className="muted cp-sent">{u.exclude.length} of {MAX_EXCLUDE} excluded.</p>}
            </>
          )}
        </div>
        <div className="sheet-actions">
          <button type="button" className="primary" disabled={!!why} aria-describedby={why ? `${id}-why` : undefined} onClick={() => onDone(u)}>Done · {stocksWord(n)}</button>
          {why && <span id={`${id}-why`} className="cp-err">{why}</span>}
        </div>
      </div>
    </Sheet>
  );
}
