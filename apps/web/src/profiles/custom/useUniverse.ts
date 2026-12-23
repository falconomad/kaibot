// Which stocks (#1914): the picker's state, the owner's lists and one ticker's check, without DOM, for both apps. A picked
// stock goes through the same check as Stock lists; only an accepted ticker can be added.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../../lib/api";
import { rulesRpc } from "../../lib/rulesRpc";
import { type Item, DB_UPDATE, POLL_LIMIT_MS, POLL_MS, checkGate, isMissingFunction, itemFromCheck, rpcErrorText, savedSymbols } from "../../lib/tickers";
import { MAX_EXCLUDE, MAX_PICKED, TICKER, blocker, count, type ListRef, type Universe, type Ways } from "./universe";

export const TABS = ["S&P 500", "Sectors", "My lists", "Pick stocks", "Exclude"] as const;
export type UniTab = (typeof TABS)[number];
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
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []); // a page kept behind another comes back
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

// The S&P 500 wall: two dozen of its largest names (decorative; a sample of the 497).
export const WALL = "NVDA AAPL MSFT AMZN GOOGL META AVGO LLY JPM V XOM UNH COST HD PG NFLX CAT KO GE ORCL WMT CRM MCD NEE".split(" ");
const SUGGEST = ["MSFT", "AAPL", "AMZN", "JPM", "WMT", "CAT", "KO", "TSLA", "XOM", "CVX", "OXY", "NEE"];
/** "Or tap one": a few large names that are not in yet. */
export const suggest = (have: string[]) => SUGGEST.filter((t) => !have.includes(t)).slice(0, 7);

export function useUniverse(open: boolean, value: Universe, ways: Ways, first?: UniTab) {
  const [u, setU] = useState<Universe>(value);
  const [tab, setTab] = useState<UniTab>(first ?? (value.mode === "sectors" ? "Sectors" : value.mode === "list" ? "My lists" : value.mode === "picked" ? "Pick stocks" : "S&P 500"));
  const [typed, setTyped] = useState<string | null>(null);
  const lists = useLists();
  const chk = useCheck();
  useEffect(() => { if (open) setU(value); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const L = lists.data ?? [];
  const n = count(u, L);
  const why = blocker(u, L);
  const ex = new Set(u.exclude);
  const shut: Record<UniTab, boolean> = { "S&P 500": false, Sectors: !ways.sectors, "My lists": !ways.list, "Pick stocks": !ways.picked, Exclude: !ways.exclude };
  const later = TABS.filter((t) => shut[t]);

  const pick = (s: string) => setU((x) => (x.picked.includes(s) || x.picked.length >= MAX_PICKED ? x : { ...x, mode: "picked", picked: [...x.picked, s] }));
  const ask = (s: string) => { if (!TICKER.test(s)) { setTyped("That does not look like a US stock ticker (1 to 5 letters, for example PLTR)."); return; } setTyped(null); chk.ask(s); };
  const exclude = (s: string) => {
    if (!TICKER.test(s)) { setTyped("That does not look like a US stock ticker (1 to 5 letters, for example PLTR)."); return; }
    setTyped(null);
    setU((x) => (x.exclude.includes(s) || x.exclude.length >= MAX_EXCLUDE ? x : { ...x, exclude: [...x.exclude, s] }));
  };
  return { u, setU, tab, go: (t: UniTab) => { setTab(t); setTyped(null); }, typed, lists, L, chk, n, why, ex, shut, later, pick, ask, exclude };
}
