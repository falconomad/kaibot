// Which stocks (#1914, profiles_v1.md 3.7): a sheet with five tabs, S&P 500 · Sectors · My lists · Pick stocks ·
// Exclude, and a live count at the top. Its own chunk, loaded when opened. A picked stock goes through the same check as
// Stock lists (kb_check_ticker, then the checker on Vercel; lib/tickers.ts): only an accepted ticker can be added, a
// refused one shows the server's reason and is never saved. My lists are the owner's checked lists (kb_rules' list ids,
// kb_ticker_lists' members), edited in Stock lists, not here. Visuals are provisional until Design's INTERACTIONS.md;
// the state, the limits and the saved settings are universe.ts.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { Sheet } from "../../components/Sheet";
import { Toggle } from "./inputs";
import { StockBadge } from "../../components/StockBadge";
import { SectorBubbles } from "./Bubbles";
import { Icon, ICON } from "./icons";
import { SOON } from "./controls";
import { api } from "../../lib/api";
import { onTabKeys, tabProps } from "../../lib/a11y";
import { rulesRpc } from "../../lib/rulesRpc";
import { POLL_LIMIT_MS, POLL_MS, checkGate, isMissingFunction, itemFromCheck, rpcErrorText, savedSymbols, DB_UPDATE, type Item } from "../../lib/tickers";
import { MY_LISTS } from "../../components/RuleListPick";
import {
  MAX_EXCLUDE, MAX_PICKED, TICKER, blocker, count, pickedSectors, stocksWord, tapSector, type ListRef, type Universe, type Ways,
} from "./universe";

const TABS = ["S&P 500", "Sectors", "My lists", "Pick stocks", "Exclude"] as const;
export type UniTab = (typeof TABS)[number];
type Tab = UniTab;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** The owner's lists: ids from kb_rules, members from kb_ticker_lists (by name). */
export function useLists() {
  return useQuery({
    queryKey: ["profiles", "universe-lists"],
    queryFn: async (): Promise<ListRef[]> => {
      const lib = (await rulesRpc.rules()) as { lists?: { id: number; name: string; size: number }[] } | null;
      const names = await api.tickerLists().catch(() => null);
      return (lib?.lists ?? []).map((l) => {
        const full = names?.lists.find((x) => x.name === l.name);
        return { id: Number(l.id), name: String(l.name), size: Number(l.size), symbols: full ? savedSymbols(full) : undefined };
      });
    },
    staleTime: 60_000,
  });
}

/** One ticker's check, as Stock lists does it: today's answer or a pending row, then the checker on Vercel, polling. */
function useCheck() {
  const [items, setItems] = useState<Item[]>([]);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const settle = (next: Item) => alive.current && setItems((xs) => xs.map((x) => (x.symbol === next.symbol ? next : x)));
  async function check(symbol: string) {
    try {
      let c = await checkGate(async () => {
        const first = await api.checkTicker(symbol);
        if (first?.status !== "pending" || !alive.current) return first;
        return (await api.runTickerCheck(symbol).catch(() => null)) ?? first;
      });
      const t0 = Date.now();
      for (;;) {
        if (!alive.current) return;
        if (c?.status !== "pending") { settle(itemFromCheck({ ...c, symbol })); return; }
        if (Date.now() - t0 >= POLL_LIMIT_MS) { settle({ symbol, state: "slow" }); return; }
        await sleep(POLL_MS);
        c = await api.checkTicker(symbol);
      }
    } catch (e) {
      settle({ symbol, state: "error", reason: isMissingFunction(e) ? DB_UPDATE : rpcErrorText(e) });
    }
  }
  return {
    items,
    ask(symbol: string) {
      if (items.some((i) => i.symbol === symbol)) return;
      setItems((xs) => [{ symbol, state: "checking" }, ...xs]);
      void check(symbol);
    },
  };
}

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

// The S&P 500 wall: two dozen of its largest names (decorative; a sample of the 497).
const WALL = "NVDA AAPL MSFT AMZN GOOGL META AVGO LLY JPM V XOM UNH COST HD PG NFLX CAT KO GE ORCL WMT CRM MCD NEE".split(" ");
const SUGGEST = ["MSFT", "AAPL", "AMZN", "JPM", "WMT", "CAT", "KO", "TSLA", "XOM", "CVX", "OXY", "NEE"];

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
  const list = SUGGEST.filter((t) => !have.includes(t)).slice(0, 7);
  if (!list.length) return null;
  return (
    <div className="cp-suggest">
      <span className="muted cp-sent">Or tap one</span>
      <span className="cp-suggest-row">{list.map((t) => <button key={t} type="button" className="cp-tile" aria-label={`${verb} ${t}`} onClick={() => tap(t)}><StockBadge symbol={t} size={40} /></button>)}</span>
    </div>
  );
}

export function UniversePicker({ open, value, ways, tab: first, onDone, onClose }: { open: boolean; value: Universe; ways: Ways; tab?: UniTab; onDone: (u: Universe) => void; onClose: () => void }) {
  const [u, setU] = useState<Universe>(value);
  const [tab, setTab] = useState<Tab>(first ?? (value.mode === "sectors" ? "Sectors" : value.mode === "list" ? "My lists" : value.mode === "picked" ? "Pick stocks" : "S&P 500"));
  const [typed, setTyped] = useState<string | null>(null);
  const lists = useLists();
  const chk = useCheck();
  const id = useId();
  useEffect(() => { if (open) setU(value); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const L = lists.data ?? [];
  const n = count(u, L);
  const why = blocker(u, L);
  const ex = new Set(u.exclude);
  const shut: Record<Tab, boolean> = { "S&P 500": false, Sectors: !ways.sectors, "My lists": !ways.list, "Pick stocks": !ways.picked, Exclude: !ways.exclude };
  const later = TABS.filter((t) => shut[t]);

  const pick = (s: string) => setU((x) => (x.picked.includes(s) || x.picked.length >= MAX_PICKED ? x : { ...x, mode: "picked", picked: [...x.picked, s] }));
  const ask = (s: string) => { if (!TICKER.test(s)) { setTyped("That does not look like a US stock ticker (1 to 5 letters, for example PLTR)."); return; } setTyped(null); chk.ask(s); };
  const exclude = (s: string) => {
    if (!TICKER.test(s)) { setTyped("That does not look like a US stock ticker (1 to 5 letters, for example PLTR)."); return; }
    setTyped(null);
    setU((x) => (x.exclude.includes(s) || x.exclude.length >= MAX_EXCLUDE ? x : { ...x, exclude: [...x.exclude, s] }));
  };

  return (
    <Sheet open={open} onClose={onClose} title="Which stocks">
      <div className="cp-uni">
        <p className="cp-uni-count num" role="status" aria-live="polite"><b>{stocksWord(n)}</b></p>
        <div role="tablist" aria-label="Which stocks" className="cp-tabs" onKeyDown={(e: KeyboardEvent<HTMLElement>) => onTabKeys(e)}>
          {TABS.map((t) => (
            <button key={t} type="button" id={`${id}-t${t}`} aria-controls={`${id}-p`} {...tabProps(tab === t)} disabled={shut[t]} onClick={() => { setTab(t); setTyped(null); }}>{t}</button>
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
