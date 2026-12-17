// "Picks from: one of my lists" (R4 field 1, decision 25 section 2 point 1): the saved lists of My lists as cards, and
// the live ticker check of the chosen list, with each refused ticker's reason. Same check as My lists (kb_check_ticker,
// then the checker on Vercel, at most five at once; lib/tickers.ts): only an accepted ticker counts, and a list with a
// refused or unchecked ticker blocks freezing. Lists are edited in Stock lists (/rule/lists), not here (one place for
// one thing); the retired page's "My lists" address keeps working.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { RadioGroup } from "./ConfigControls";
import { StockBadge } from "./StockBadge";
import { api } from "../lib/api";
import { useAnnounce } from "../lib/a11y";
import {
  POLL_LIMIT_MS, POLL_MS, checkGate, isMissingFunction, itemFromCheck, itemFromSaved, rpcErrorText, savedSymbols, DB_UPDATE,
  type Item, type SavedList,
} from "../lib/tickers";
import { LIST_MIN, listFit, type ListInfo } from "../lib/rules";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** Stock lists in the Rule area (owner, 14 Dec 2026); `?list=<name>` opens that list. */
export const MY_LISTS = "/rule/lists";
export const listHref = (name?: string | null) => (name ? `${MY_LISTS}?list=${encodeURIComponent(name)}` : MY_LISTS);

/** The chosen list's tickers, checked live; reports the tally to the builder. */
export function useListCheck(list: SavedList | null): { items: Item[]; info: ListInfo | null; retry: (s: string) => void } {
  const [items, setItems] = useState<Item[]>([]);
  const alive = useRef(true);
  const started = useRef(new Set<string>());
  useEffect(() => () => { alive.current = false; }, []);
  useEffect(() => {
    started.current.clear();
    setItems(list ? list.symbols.map(itemFromSaved) : []);
  }, [list?.name, list?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const settle = (symbol: string, next: Item) =>
    alive.current && setItems((xs) => xs.map((x) => (x.symbol === symbol && (x.state === "checking" || x.state === "slow") ? next : x)));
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
        if (c?.status !== "pending") { settle(symbol, itemFromCheck({ ...c, symbol })); return; }
        if (Date.now() - t0 >= POLL_LIMIT_MS) { settle(symbol, { symbol, state: "slow" }); return; }
        await sleep(POLL_MS);
        c = await api.checkTicker(symbol);
      }
    } catch (e) {
      settle(symbol, { symbol, state: "error", reason: isMissingFunction(e) ? DB_UPDATE : rpcErrorText(e) });
    } finally { started.current.delete(symbol); }
  }
  useEffect(() => {
    for (const i of items) if (i.state === "checking" && !started.current.has(i.symbol)) { started.current.add(i.symbol); void check(i.symbol); }
  }, [items]); // eslint-disable-line react-hooks/exhaustive-deps

  const info: ListInfo | null = list ? {
    name: list.name,
    accepted: items.filter((i) => i.state === "accepted").length,
    refused: items.filter((i) => i.state === "refused" || i.state === "error").map((i) => i.symbol),
    checking: items.filter((i) => i.state === "checking" || i.state === "slow").length,
  } : null;
  return { items, info, retry: (s) => setItems((xs) => xs.map((x) => (x.symbol === s ? { symbol: s, state: "checking" } : x))) };
}

/** The saved lists as cards (a radio group). */
export function ListPicker({ value, onChange }: { value: string | null; onChange: (name: string) => void }) {
  const lists = useQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 60_000, retry: (n, e) => !isMissingFunction(e) && n < 1 });
  if (lists.isPending) return <span className="sk rules-sk-tiles" role="status" aria-label="Loading your lists" />;
  if (lists.isError) return <p className="muted rules-note">{isMissingFunction(lists.error) ? "Saved lists need a database update that isn't applied yet." : `Couldn't load your lists: ${rpcErrorText(lists.error)}`}</p>;
  const saved = lists.data.lists;
  if (!saved.length) return <p className="muted rules-note">You have no saved lists yet. Make one in <Link to={MY_LISTS}>Stock lists ›</Link>, or choose “A theme” to start from one.</p>;
  return (
    <RadioGroup label="Your lists" className="rules-tiles" optClass="rules-tile" value={value} onChange={onChange}
      options={saved.map((l) => {
        const syms = savedSymbols(l);
        return { value: l.name, label: `${l.name}: ${syms.length} tickers`, description: syms.slice(0, 8).join(", "),
          content: <span className="rules-tile-in">
            <span className="rules-tile-top"><b>{l.name}</b><span className="rules-dot" aria-hidden="true" /></span>
            <Stack symbols={syms} />
            <span className="muted rules-tile-meta">{syms.length} ticker{syms.length === 1 ? "" : "s"} · {listFit(syms.length)}</span>
          </span> };
      })} />
  );
}

export function useSavedList(name: string | null): SavedList | null {
  const lists = useQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 60_000, enabled: !!name, retry: (n, e) => !isMissingFunction(e) && n < 1 });
  return name ? lists.data?.lists.find((l) => l.name === name) ?? null : null;
}

export function Stack({ symbols }: { symbols: string[] }) {
  const shown = symbols.length > 5 ? symbols.slice(0, 4) : symbols;
  return (
    <span className="rules-stack" aria-hidden="true">
      {shown.map((s) => <StockBadge key={s} symbol={s} size={28} />)}
      {symbols.length > shown.length && <b className="num">+{symbols.length - shown.length}</b>}
    </span>
  );
}

/** The check of the chosen list: a tally, then the refused and still-checking tickers with their reason, then the rest. */
export function ListCheck({ items, info, retry, editLink = true, holds = null }: { items: Item[]; info: ListInfo; retry: (s: string) => void; editLink?: boolean;
  /** B7-4: the rule's "Buys from the top"; the list needs at least that many accepted stocks */
  holds?: number | null }) {
  const need = Math.max(LIST_MIN, holds ?? LIST_MIN);
  const said = useAnnounce(items, (changed) => changed.filter((i) => i.state !== "checking")
    .map((i) => (i.state === "accepted" ? `${i.symbol} accepted.` : `${i.symbol} refused: ${i.reason ?? ""}`)).join(" "));
  const order = (i: Item) => (i.state === "refused" || i.state === "error" ? 0 : i.state === "slow" || i.state === "checking" ? 1 : 2);
  return (
    <div className="rules-check">
      <p className="num rules-tally">{info.accepted} accepted{info.refused.length ? ` · ${info.refused.length} refused` : ""}{info.checking ? ` · ${info.checking} checking` : ""}
        {info.accepted < need && !info.checking ? (holds ? ` · the rule holds ${holds}, so it needs at least ${need}` : ` · a rule needs at least ${need}`) : ""}</p>
      <ul className="chips" aria-label={`Tickers in ${info.name}`}>
        {[...items].sort((a, b) => order(a) - order(b)).map((i) => (
          <li key={i.symbol} className={`chip rules-chip ${i.state}`}
            aria-label={i.state === "accepted" ? `${i.symbol}, accepted` : i.state === "checking" ? `${i.symbol}, checking` : i.state === "slow" ? `${i.symbol}, waiting for the checker` : `${i.symbol}, refused: ${i.reason ?? ""}`}>
            {i.state === "accepted" ? <StockBadge symbol={i.symbol} size={28} /> : null}
            <b className="num">{i.symbol}</b>
            {i.state === "checking" && <span className="muted">Checking</span>}
            {i.state === "slow" && <><span className="muted">Waiting for the checker</span><button type="button" className="linkbtn" onClick={() => retry(i.symbol)}>Retry</button></>}
            {(i.state === "refused" || i.state === "error") && <span className="rules-why">{i.state === "error" ? "Not checked" : "Refused"} · {i.reason}</span>}
          </li>
        ))}
      </ul>
      <span className="sr-only" role="status">{said}</span>
      {editLink && <p className="muted rules-note">To change this list, edit it in <Link to={listHref(info.name)}>Stock lists ›</Link></p>}
    </div>
  );
}
