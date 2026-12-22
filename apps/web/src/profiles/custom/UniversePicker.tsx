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
import { api } from "../../lib/api";
import { onTabKeys, tabProps } from "../../lib/a11y";
import { rulesRpc } from "../../lib/rulesRpc";
import { POLL_LIMIT_MS, POLL_MS, checkGate, isMissingFunction, itemFromCheck, rpcErrorText, savedSymbols, DB_UPDATE, type Item } from "../../lib/tickers";
import { MY_LISTS } from "../../components/RuleListPick";
import {
  MAX_EXCLUDE, MAX_PICKED, SECTOR_SYMBOLS, SECTOR_WORDS, TICKER, blocker, count, stocksWord, type ListRef, type Universe,
} from "./universe";

const TABS = ["S&P 500", "Sectors", "My lists", "Pick stocks", "Exclude"] as const;
type Tab = (typeof TABS)[number];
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

export function UniversePicker({ open, value, onDone, onClose }: { open: boolean; value: Universe; onDone: (u: Universe) => void; onClose: () => void }) {
  const [u, setU] = useState<Universe>(value);
  const [tab, setTab] = useState<Tab>(value.mode === "sectors" ? "Sectors" : value.mode === "list" ? "My lists" : value.mode === "picked" ? "Pick stocks" : "S&P 500");
  const [typed, setTyped] = useState<string | null>(null);
  const lists = useLists();
  const chk = useCheck();
  const id = useId();
  useEffect(() => { if (open) setU(value); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const L = lists.data ?? [];
  const n = count(u, L);
  const why = blocker(u, L);
  const ex = new Set(u.exclude);

  const toggleSector = (c: string) => setU((x) => {
    const has = x.sectors.includes(c);
    return { ...x, mode: "sectors", sectors: has ? x.sectors.filter((s) => s !== c) : [...x.sectors, c] };
  });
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
            <button key={t} type="button" id={`${id}-t${t}`} aria-controls={`${id}-p`} {...tabProps(tab === t)} onClick={() => { setTab(t); setTyped(null); }}>{t}</button>
          ))}
        </div>
        <div role="tabpanel" id={`${id}-p`} aria-labelledby={`${id}-t${tab}`} className="cp-uni-panel">
          {tab === "S&P 500" && (
            <div className="cp-row-head">
              <span className="cp-row-name"><b>The whole S&amp;P 500 as it is each day</b><span className="muted cp-sent">About {stocksWord(Object.values(SECTOR_SYMBOLS).flat().length)}, updated as the index changes.</span></span>
              <Toggle name="The whole S&P 500" on={u.mode === "sp500"} onChange={(on) => setU((x) => ({ ...x, mode: on ? "sp500" : x.sectors.length ? "sectors" : x.picked.length ? "picked" : x.listId != null ? "list" : "sp500" }))} />
            </div>
          )}
          {tab === "Sectors" && (
            <div className="cp-chips">
              {SECTOR_WORDS.map(([c, w]) => (
                <button key={c} type="button" className={`chip-btn cp-sec pf-sec-${c}`} aria-pressed={u.mode === "sectors" && u.sectors.includes(c)} onClick={() => toggleSector(c)}>
                  {w} <span className="num">{SECTOR_SYMBOLS[c].length}</span>
                </button>
              ))}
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
                      <b>{l.name}</b><span className="muted num">{stocksWord(l.size)}</span>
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
              {u.picked.length > 0 && (
                <ul className="cp-results" aria-label="Picked stocks">
                  {u.picked.map((s) => <li key={s}><b className="num">{s}</b><button type="button" aria-label={`Remove ${s}`} onClick={() => setU((x) => ({ ...x, picked: x.picked.filter((p) => p !== s) }))}>Remove</button></li>)}
                </ul>
              )}
              <p className="muted cp-sent">{u.picked.length} of {MAX_PICKED} picked.</p>
            </>
          )}
          {tab === "Exclude" && (
            <>
              <Search label="Never buy" onSubmit={exclude} error={typed} />
              {u.exclude.length ? (
                <ul className="cp-results" aria-label="Excluded stocks">
                  {u.exclude.map((s) => <li key={s}><b className="num">{s}</b><button type="button" aria-label={`Remove ${s}`} onClick={() => setU((x) => ({ ...x, exclude: x.exclude.filter((p) => p !== s) }))}>Remove</button></li>)}
                </ul>
              ) : <p className="muted">Nothing excluded.</p>}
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
