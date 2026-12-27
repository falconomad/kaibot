// The state of the owner's stock lists, for the web and the native app alike (decision 29): the live ticker check of a list,
// the list editor (My lists) and the pick of themes. React only: each app gives its own calls (`makeListHooks`), so there is
// one copy of what happens when. Never a component, never the DOM.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from "react";
import themesJson from "../../data/themes.json";
import sectorFile from "../../data/sector_lists.json";
import { outside } from "../../profiles/custom/universe";
import { companyName, searchCompanies } from "../companies";
import type { Themes } from "../config";
import { ENTER_MAX, LIST_MIN as RULE_LIST_MIN, listFit, usedByLine, type ListInfo } from "../rules";
import type { Library } from "../rulesCore";
import { SECTOR_NAME_PREFIX, isSectorKey, readySectors, withSectors, type ReadySector, type SectorFile } from "../sectorlists";
import { freeName, themeBlocker, themeListName, themeUnion } from "../themelists";
import {
  DB_UPDATE, MAX_NAME, MAX_TICKERS, NOT_A_TICKER, POLL_LIMIT_MS, POLL_MS, addable, checkGate, isMissingFunction, itemFromCheck, itemFromSaved, listWords,
  looksLikeTicker, needsCheck, parseTickers, rpcErrorText, saveBlocker, savedSymbols, tally, type Item, type SavedList, type TickerCheck,
} from "../tickers";

/** The owner-only list functions (kb_ticker_lists, kb_save_ticker_list, kb_delete_ticker_list, kb_check_ticker) and the
 *  checker beside them (`runTickerCheck`: null when this app has none; the Mac's worker answers then). */
export interface ListsApi {
  tickerLists: () => Promise<{ lists: SavedList[] }>;
  saveTickerList: (name: string, symbols: string[]) => Promise<unknown>;
  deleteTickerList: (name: string) => Promise<unknown>;
  checkTicker: (symbol: string) => Promise<TickerCheck>;
  runTickerCheck: (symbol: string) => Promise<TickerCheck | null>;
}

export const NEW_LIST = "\u0000new";
/** Set once kb_delete_ticker_list answered "does not exist" (database update not applied yet); kept for the session. */
let deleteMissing = false;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** B7-12 (#1629): how long "Removed AAPL · Undo" stays. */
export const UNDO_MS = 5000;

/** B7-10 (#1627): a company typed by name ("Nvidia", "general motors") becomes its ticker when the shipped names know it
 *  and the words are not already a known ticker; anything else is kept as typed, for the ticker check. */
export function resolveTyped(raw: string): string | null {
  const t = raw.trim().replace(/^\$/, "");
  if (!t) return null;
  if (companyName(t.toUpperCase()) !== t.toUpperCase()) return t.toUpperCase(); // a shipped ticker
  if (t.length <= 4 && looksLikeTicker(t.toUpperCase())) return null; // short and ticker-shaped: a ticker, kept as typed
  const hit = searchCompanies(t, 1)[0];
  return hit && hit.name.toLowerCase().includes(t.toLowerCase()) ? hit.symbol : null;
}
/** B7-11 (#1628): a list's fit for a rule, in a few words for its row. */
export const fitShort = (symbols: string[]) => {
  const n = symbols.length, out = outside(symbols).length;
  return out ? `take ${out} off for a rule` : n < RULE_LIST_MIN ? `needs ${RULE_LIST_MIN - n} more for a rule` : `ready for a rule (up to ${Math.min(n, ENTER_MAX)})`;
};
/** The same in the editor's tally. R33-APP-1: a list with a stock no rule can have was "ready", and Save of the rule refused it. */
export const fitLine = (symbols: string[]) => (outside(symbols).length ? fitShort(symbols) : listFit(symbols.length));

/** Whether the shipped names have a company whose name contains these words ("general mo"). */
const nameHit = (v: string) => { const t = v.trim().toLowerCase(); return t.length >= 2 && searchCompanies(t, 3).some((h) => h.name.toLowerCase().includes(t)); };
/** Several tickers pasted at once ("NBIS CRWV FSLY"): every word looks like a ticker and none is a company's name. */
const looksLikeList = (v: string) => {
  const ws = v.trim().split(/\s+/);
  return ws.length > 1 && ws.every((w) => looksLikeTicker(w.toUpperCase()) && w.length <= 5) && !searchCompanies(v.trim(), 1).some((h) => h.name.toLowerCase().includes(v.trim().toLowerCase()));
};

/** #1015: a saved list's tickers that need their own history download (catalogue stocks come with the index). */
export const historySymbols = (l: SavedList) =>
  l.symbols.filter((s) => typeof s === "string" || !s.in_catalogue).map((s) => String(typeof s === "string" ? s : s.symbol).toUpperCase());
/** What is said when tickers are added or a check is answered (#327). */
export function checkWords(changed: Item[]): string {
  const started = changed.filter((i) => i.state === "checking").map((i) => i.symbol);
  const answers = changed.filter((i) => i.state !== "checking").map((i) =>
    i.state === "accepted" ? `${i.symbol} accepted.`
    : i.state === "slow" ? `${i.symbol}: no checker has answered yet. Try again in a minute.`
    : i.state === "error" ? `${i.symbol} not checked: ${i.reason ?? ""}`.trim()
    : `${i.symbol} refused: ${i.reason ?? ""}`.trim());
  return [...(started.length ? [`Checking ${listWords(started)}.`] : []), ...answers].join(" ");
}

/** C7-7 (#1615): the S&P 500's sectors as ready lists: those that fit a list first; the larger ones after, with the reason. */
export const SECTORS = readySectors(sectorFile as SectorFile).sort((a, b) => Number(b.fits) - Number(a.fits));
export const SECTORS_AS_OF = (sectorFile as SectorFile).as_of;
/** The themes the server's config names, else the ones shipped with the app. */
export const themesOf = (got: unknown): Themes => (got && typeof got === "object" && Object.keys(got).length ? got as Themes : (themesJson as Themes));

/** A new or renamed list whose name another list already has. */
export const nameTaken = (n: string) => `You already have a list called "${n}". Choose another name, or open that list to change it.`;

type ThemeSave = { kind: "idle" } | { kind: "saving" } | { kind: "error"; text: string };
export type ListEditor = ReturnType<ReturnType<typeof makeListHooks>["useListEditor"]>;

export function makeListHooks(api: ListsApi, library: () => Promise<Library>) {
  /** The chosen list's tickers, checked live; reports the tally to the builder. */
  function useListCheck(list: SavedList | null): { items: Item[]; info: ListInfo | null; retry: (s: string) => void } {
    const [items, setItems] = useState<Item[]>([]);
    const alive = useRef(true);
    const started = useRef(new Set<string>());
    useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []); // a page kept behind another comes back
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

  function useSavedList(name: string | null): SavedList | null {
    const lists = useQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 60_000, enabled: !!name, retry: (n, e) => !isMissingFunction(e) && n < 1 });
    return name ? lists.data?.lists.find((l) => l.name === name) ?? null : null;
  }

  /** All of the list editor's state (My lists, /rule/lists). N7-4 (#1603): it edits the owner's saved lists only
   *  (kb_save_ticker_list, kb_delete_ticker_list); the retired day rules' draft it once also wrote into is gone. */
  function useListEditor(active = true) {
    const qc = useQueryClient();
    const lists = useQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, enabled: active, staleTime: 60_000, refetchOnWindowFocus: false,
      retry: (n, e) => !isMissingFunction(e) && n < 1 });
    // C7-13 (#1676): which rules pick from each list (the library is cached; the builder reads the same)
    const ruleLib = useQuery({ queryKey: ["rules"], queryFn: library, enabled: active, staleTime: 30_000, refetchOnWindowFocus: false });
    const [sel, setSel] = useState<string>(NEW_LIST);
    const [name, setName] = useState("");
    const [items, setItems] = useState<Item[]>([]);
    const [draft, setDraft] = useState("");
    const [msg, setMsg] = useState<string | null>(null);
    const [save, setSave] = useState<{ kind: "idle" | "saving" | "saved" } | { kind: "error"; text: string }>({ kind: "idle" });
    const [del, setDel] = useState<{ kind: "idle" | "confirm" | "busy" } | { kind: "error"; text: string }>({ kind: "idle" });
    // #1015: the tickers of the last save, so the history question is put once for that save
    const [asked, setAsked] = useState<{ at: number; symbols: string[] } | null>(null);
    // the name of the last save of this list, also when it was changed again meanwhile; null after another was opened
    const [landed, setLanded] = useState<string | null>(null);
    // B7-12: the last ticker removed, for Undo
    const [removed, setRemoved] = useState<{ item: Item; at: number } | null>(null);
    useEffect(() => {
      if (!removed) return;
      const t = setTimeout(() => setRemoved(null), UNDO_MS);
      return () => clearTimeout(t);
    }, [removed]);
    const [, force] = useState(0);
    const touched = useRef(false);
    // which opening of a list this is, the changes made since, the opening whose save is under way, the names it tried to save
    const opened = useRef(0), version = useRef(0), saving = useRef(-1), turn = useRef(0), tried = useRef(new Set<string>()), clean = useRef(0), seen = useRef<string | null | undefined>(undefined); // clean: `version` when it was last as saved
    const alive = useRef(true);
    const started = useRef(new Set<string>());
    useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []); // a page kept behind another comes back

    const settle = (symbol: string, next: Item) =>
      alive.current && setItems((xs) => xs.map((x) => (x.symbol === symbol && (x.state === "checking" || x.state === "slow") ? next : x)));

    // Check every ticker that needs it: kb_check_ticker (owner-only; today's answer or a pending row), then, while
    // pending, the checker on Vercel. With no answer yet, ask kb_check_ticker again every 2 s (the Mac worker may answer);
    // after about 10 s say "Waiting for the checker", with Retry. At most 5 tickers are checked at once.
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
      for (const s of needsCheck(items)) if (!started.current.has(s)) { started.current.add(s); void check(s); }
    }, [items]); // eslint-disable-line react-hooks/exhaustive-deps

    const t = tally(items);
    const renew = () => Promise.all([["tickerLists"], ["rules"], ["profiles", "universe-lists"]].map((queryKey) => qc.invalidateQueries({ queryKey }))); // New rule and the builder read the lists under their own names

    const change = (fn: () => void) => { touched.current = true; version.current++; if (saving.current !== opened.current) setSave({ kind: "idle" }); setDel({ kind: "idle" }); fn(); };
    function add(raw: string) {
      const { add: fresh, overflow } = addable(items.map((i) => i.symbol), parseTickers(raw));
      setMsg(overflow ? `${overflow} left out: a list holds at most ${MAX_TICKERS} tickers.` : null);
      if (!fresh.length) return;
      change(() => setItems((xs) => [...xs, ...fresh.map((s): Item => (looksLikeTicker(s) ? { symbol: s, state: "checking" } : { symbol: s, state: "refused", reason: NOT_A_TICKER }))]));
    }
    const saved = lists.data?.lists ?? [];
    const cur = saved.find((l) => l.name === sel) ?? null;
    // changed on another page or device: nothing was typed here, so the editor shows the list as it is saved now
    useEffect(() => { if (!cur || cur.updated_at === seen.current) return; seen.current = cur.updated_at; if (version.current === clean.current) setItems(cur.symbols.map(itemFromSaved)); }, [cur?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
    const okSyms = t.accepted.map((i) => i.symbol);
    const same = !!cur && cur.name === name.trim() && !t.refused.length && !t.checking.length
      && savedSymbols(cur).sort().join() === [...okSyms].sort().join();

    return {
      lists, saved, sel, cur, name, items, draft, msg, save, del, t, same, isNew: sel === NEW_LIST, asked, removed, landed,
      /** C7-13: "Used by: 12-month leaders (draft)" for a saved list, or null */
      usedBy: (list: string) => usedByLine(ruleLib.data?.rules ?? [], list),
      deleteMissing: () => deleteMissing,
      /** The page went back to the lists: what the last save named is no longer what the address waits for. */
      left: () => setLanded(null),
      pick(l: SavedList | null, typed?: { name: string; symbols: string[] } | null) {
        opened.current++; tried.current.clear(); setLanded(null); // the answer to a save of the list left behind is not this list's
        change(() => {
          started.current.clear();
          setSel(l ? l.name : NEW_LIST); setName(l ? l.name : typed?.name ?? ""); setDraft(""); setMsg(null); setAsked(null);
          setItems(l ? l.symbols.map(itemFromSaved) : (typed?.symbols ?? []).map((s): Item => (looksLikeTicker(s) ? { symbol: s, state: "checking" } : { symbol: s, state: "refused", reason: NOT_A_TICKER })));
        });
        clean.current = version.current; seen.current = l?.updated_at;
      },
      setName: (v: string) => change(() => setName(v.slice(0, MAX_NAME))),
      setDraft(v: string) {
        // Typing a separator (or pasting a list) adds what came before it; the unfinished last word stays in the box.
        if (!/[\s,;|]/.test(v)) { setDraft(v); return; }
        // B7-10: a company name with spaces ("general motors") stays in the box while the shipped names match it
        if (!/[,;|]/.test(v) && v.trim().split(/\s+/).length <= 4 && nameHit(v) && !looksLikeList(v)) { setDraft(v); return; }
        const parts = v.split(/[\s,;|]+/);
        const tail = /[\s,;|]$/.test(v) ? "" : parts.pop() ?? "";
        add(parts.join(" "));
        setDraft(tail);
      },
      commit() {
        // B7-10: one name or ticker typed: the company it names, when the shipped names know it
        const one = !/[,;|]/.test(draft) ? resolveTyped(draft) : null;
        add(one ?? draft); setDraft("");
      },
      /** B7-10: a suggestion tapped */
      addSymbol(symbol: string) { add(symbol); setDraft(""); },
      drop: (symbol: string) => change(() => {
        const item = items.find((x) => x.symbol === symbol);
        if (item) setRemoved({ item, at: items.indexOf(item) });
        setItems((xs) => xs.filter((x) => x.symbol !== symbol));
      }),
      undo() {
        if (!removed) return;
        const { item, at } = removed;
        setRemoved(null);
        change(() => setItems((xs) => (xs.some((x) => x.symbol === item.symbol) ? xs : [...xs.slice(0, at), item, ...xs.slice(at)])));
      },
      retry: (symbol: string) => change(() => setItems((xs) => xs.map((x) => (x.symbol === symbol ? { symbol, state: "checking" } : x)))),
      // (a page kept behind another takes its answers too: it is right when it is shown again)
      async saveList() {
        if (saving.current === opened.current || saveBlocker(name, items)) return;
        const nm = name.trim(), page = opened.current, at = version.current;
        saving.current = page; const mine = ++turn.current;
        setSave({ kind: "saving" });
        try {
          // a name that another list has would replace that list without a word (kb_save_ticker_list saves by name); one
          // this page sent before is its own: the answer was lost
          // (a read that fails says nothing about the names: then nothing is saved)
          if (nm !== sel && !tried.current.has(nm)) {
            const now = await qc.fetchQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 0, networkMode: "always" });
            if (now.lists.some((l) => l.name === nm)) {
              if (page === opened.current) setSave({ kind: "error", text: nameTaken(nm) });
              return;
            }
          }
          if (page === opened.current) tried.current.add(nm);
          await api.saveTickerList(nm, okSyms);
          if (page === opened.current) {
            touched.current = true;
            setSel(nm); setLanded(nm); tried.current.clear();
            // what was changed while the answer was on its way stays on the page, and is not called saved
            if (at === version.current) { setName(nm); setItems((xs) => xs.filter((x) => x.state === "accepted")); setSave({ kind: "saved" }); clean.current = at; }
            else setSave({ kind: "idle" });
            setAsked({ at: Date.now(), symbols: t.accepted.filter((i) => !i.inCatalogue).map((i) => i.symbol) });
          }
          if (saving.current === page) saving.current = -1;
          await renew();
        } catch (e) { if (page === opened.current) setSave({ kind: "error", text: rpcErrorText(e) }); } finally { if (turn.current === mine && saving.current === page) saving.current = -1; }
      },
      askDelete: () => setDel({ kind: "confirm" }),
      cancelDelete: () => setDel({ kind: "idle" }),
      async deleteList() {
        if (!cur) return;
        const page = opened.current, mine = () => page === opened.current; // another list may be open by then
        setDel({ kind: "busy" });
        try {
          await api.deleteTickerList(cur.name);
          if (mine()) setDel({ kind: "idle" });
          await renew();
          if (mine()) setSel(NEW_LIST);
        } catch (e) {
          if (isMissingFunction(e)) { deleteMissing = true; setDel({ kind: "idle" }); force((n) => n + 1); }
          else if (mine()) setDel({ kind: "error", text: rpcErrorText(e) });
        }
      },
    };
  }


  /** Pick themes, see their stocks checked, save them as a list. `onSaved` gets the saved list's name. `picked` lets a
   *  parent keep the chosen themes when this unmounts: the rule builder on a phone shows one field at a time. */
  function useThemePick(plain: Themes, onSaved: (name: string) => void, picked?: [string[], Dispatch<SetStateAction<string[]>>]) {
    const themes = useMemo(() => withSectors(plain, SECTORS), [plain]);
    const qc = useQueryClient();
    const own = useState<string[]>([]);
    const [keys, setKeys] = picked ?? own;
    const [save, setSave] = useState<ThemeSave>({ kind: "idle" });
    const symbols = useMemo(() => themeUnion(themes, keys), [themes, keys]);
    const labels = keys.map((k) => themes[k]?.label ?? k);
    // one sector alone (or sectors only) is "Sector: Utilities"; anything with a theme keeps the theme name
    const name = keys.length && keys.every(isSectorKey) ? themeListName(labels).replace(/^Theme: /, SECTOR_NAME_PREFIX) : themeListName(labels);
    // the check runs on a list that is not saved yet; its "name" is only the label the check reads out
    const pseudo: SavedList | null = useMemo(() => (symbols.length ? { name: name || "these themes", updated_at: symbols.join(","), symbols: symbols.map((symbol) => ({ symbol, status: "unchecked" as const })) } : null),
      [name, symbols]);
    const check = useListCheck(pseudo);
    // the name a save was tried under: after a lost answer the list of that name is this one, not another's
    const tried = useRef<string | null>(null);
    const blocker = themeBlocker(keys, symbols)
      ?? (check.info?.checking ? "Waiting for the ticker check…" : null)
      ?? (check.info && check.info.accepted === 0 ? "No ticker of these themes passed the check." : null);

    async function saveIt() {
      if (blocker || !check.info) return;
      setSave({ kind: "saving" });
      try {
        const lists = await qc.fetchQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 0, networkMode: "always" }); // unread, it could replace one of the same name
        const nm = freeName(name, lists.lists.map((l) => l.name).filter((n) => n !== tried.current));
        tried.current = nm;
        const ok = check.items.filter((i) => i.state === "accepted").map((i) => i.symbol);
        await api.saveTickerList(nm, ok);
        await Promise.all([qc.invalidateQueries({ queryKey: ["tickerLists"] }), qc.invalidateQueries({ queryKey: ["rules"] }), qc.invalidateQueries({ queryKey: ["profiles", "universe-lists"] })]);
        setSave({ kind: "idle" });
        tried.current = null;
        setKeys([]);
        onSaved(nm);
      } catch (e) {
        setSave({ kind: "error", text: isMissingFunction(e) ? "Saved lists need a database update that isn't applied yet." : rpcErrorText(e) });
      }
    }

    const refused = check.info?.refused.length ?? 0;
    const groups: ReadySector[] = useMemo(() => [...Object.entries(plain).map(([key, t]) => ({ key, label: t.label, symbols: t.symbols, fits: true })), ...SECTORS], [plain]);
    const toggle = (key: string) => { tried.current = null; setSave({ kind: "idle" }); setKeys((xs) => (xs.includes(key) ? xs.filter((x) => x !== key) : [...xs, key])); };
    return { keys, groups, toggle, symbols, name, check, blocker, save, saveIt, refused };
  }
  return { useListCheck, useSavedList, useListEditor, useThemePick };
}
