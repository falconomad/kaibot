// Step 1's state (which stocks) and the list made in it, without the DOM, for both apps. The list editor is the one of Stock
// lists (lib/hooks/useLists.ts), so every ticker goes through the same check and a list is the same list everywhere.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { searchCompanies } from "../../lib/companies";
import { saveBlocker } from "../../lib/tickers";
import { useListEditor } from "../../lib/webLists";
import { SOON } from "../custom/rowstate";
import { MAX_EXCLUDE, SECTOR_SYMBOLS, SECTOR_WORDS, TICKER, count, fromSettings, outside, outsideWords, pickedSectors, stocksWord, tapSector, toSettings, waysOpen, type ListRef, type Universe } from "../custom/universe";
import { goesWith } from "./example";
import { ICONS } from "./model";
import type { B } from "./useBuilder";

export type Way = "sectors" | "list" | "new" | "picked";
export const LISTS_KEY = ["profiles", "universe-lists"] as const;

/** What a search finds: companies that ship with the app, and anything shaped like a ticker as typed. */
export function found(q: string): string[] {
  const t = q.trim(), hits = t ? searchCompanies(t, 6).map((h) => h.symbol) : [], typed = t.toUpperCase();
  return t && TICKER.test(typed) && !hits.includes(typed) ? [...hits, typed] : hits;
}
export const NOTHING_FOUND = "Nothing found. Type a US ticker, for example PLTR.";

export function useStocks(b: B, first: number) {
  const u = fromSettings(b.c.eff), ways = waysOpen(b.caps), qc = useQueryClient();
  const [way, setWay] = useState<Way>(b.list?.open && b.list.edit === null ? "new" : u.mode === "list" ? "list" : u.mode === "picked" ? "picked" : "sectors");
  const [sector, setSector] = useState("XLK");
  const [all, setAll] = useState(false);
  const [edit, setEdit] = useState<string | null>(b.list?.open ? b.list.edit : null);
  const put = (x: Universe) => b.c.setMany(toSettings(x));
  const n = count(u, b.lists), known = u.mode !== "list" || b.lists.some((l) => l.id === u.listId);
  const inSector = (SECTOR_SYMBOLS[sector] ?? []).filter((s) => !u.exclude.includes(s)), shown = all ? inSector : inSector.slice(0, first);
  const out = SECTOR_WORDS.filter(([c]) => !pickedSectors(u).includes(c)).map(([, w]) => w);
  return {
    u, ways, way, n, known, sector, edit, editing: way === "new" || edit !== null, shown, more: inSector.length - shown.length,
    pick: (w: Way) => {
      setWay(w); setEdit(null);
      if (b.list) b.keepList({ ...b.list, open: w === "new" && b.list.edit === null });
      if (w === "sectors" && (u.mode === "list" || u.mode === "picked")) put({ ...u, mode: "sp500", sectors: [] });
      if (w === "list" && u.mode !== "list" && b.lists.length) put({ ...u, mode: "list", listId: b.lists[0].id });
    },
    /** a list was saved here: it becomes the rule's list */
    saved: async (name: string) => {
      await qc.invalidateQueries({ queryKey: LISTS_KEY });
      const mine = (qc.getQueryData(LISTS_KEY) as ListRef[] | undefined)?.find((l) => l.name === name);
      if (mine && ways.list) put({ ...u, mode: "list", listId: mine.id });
      b.keepList(null); setWay("list"); setEdit(null);
    },
    change: setEdit, use: (id: number) => put({ ...u, mode: "list", listId: id }),
    look: (c: string) => { setSector(c); setAll(false); }, showAll: () => setAll(true),
    tap: (c: string) => { put(tapSector(u, c)); if (!pickedSectors(u).includes(c)) setSector(c); },
    leave: (s: string) => { if (!u.exclude.includes(s) && u.exclude.length < MAX_EXCLUDE) put({ ...u, exclude: [...u.exclude, s] }); },
    putBack: (s: string) => put({ ...u, exclude: u.exclude.filter((x) => x !== s) }), unpick: (s: string) => put({ ...u, picked: u.picked.filter((x) => x !== s) }),
    sectorsSay: !ways.sectors ? `Sectors: ${SOON}.` : n === 0 ? "Pick at least one sector." : `Tap a sector to take it out or put it back.${out.length ? ` Out: ${out.length > 4 ? `${out.length} sectors` : out.join(", ")}.` : ""}`,
    listsSay: b.listsState === "failed" ? "Your lists could not be read. Try again in a moment." : b.listsState === "loading" ? "Reading your lists…" : "No lists yet. Make one here.",
    options: [
      { value: "sectors", icon: ICONS.stocks, title: "All or some sectors", sub: "The S&P 500, or the parts you tap", disabled: b.busy },
      { value: "list", icon: ICONS.list, title: "One of my lists", sub: b.listsState === "ready" ? `${b.lists.length} saved` : b.listsState === "failed" ? "Your lists could not be read" : "Reading your lists…", disabled: b.busy, soon: !ways.list },
      { value: "new", icon: ICONS.plus, title: "Make a new list", sub: "Search and add stocks here", disabled: b.busy, soon: !ways.list },
      ...(u.mode === "picked" ? [{ value: "picked", icon: ICONS.check, title: "Stocks picked one by one", sub: stocksWord(u.picked.length), disabled: b.busy }] : []),
    ],
  };
}

/** A new list, or one of the owner's opened for a change; saved, it is handed to `onSaved` by its name. Until then it is kept
 *  with the rule's draft, so that going to another step and back does not lose it. */
export function useNewList(b: B, name: string | null, onSaved: (name: string) => void) {
  const ed = useListEditor();
  const loaded = name === null || ed.cur?.name === name, old = name === null ? null : ed.saved.find((l) => l.name === name) ?? null;
  useEffect(() => { if (old && !loaded) ed.pick(old); }, [old, loaded]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (ed.save.kind === "saved") onSaved(ed.name.trim()); }, [ed.save.kind]); // eslint-disable-line react-hooks/exhaustive-deps
  const have = ed.items.map((i) => i.symbol), put = useRef(false), done = ed.save.kind === "saved";
  useEffect(() => {
    if (!loaded || done) return;
    const d = b.list?.edit === name ? b.list : null;
    if (!put.current) {
      put.current = true;
      if (d) { if (name === null) ed.setName(d.name); have.filter((s) => !d.symbols.includes(s)).forEach(ed.drop); ed.addSymbol(d.symbols.join(" ")); return; }
    }
    const was = old?.symbols.map((s) => s.symbol) ?? [], alike = ed.name === (name ?? "") && have.length === was.length && have.every((s) => was.includes(s));
    if (!alike) b.keepList({ edit: name, name: ed.name, symbols: have, open: true }); else if (d) b.keepList(null);
  }, [loaded, done, ed.name, have.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  // a list with a stock no rule can have cannot be used: said here, not at the rule's own Save (R33-APP-1)
  const left = fromSettings(b.c.eff).exclude, never = outside(ed.t.accepted.map((i) => i.symbol)).filter((s) => !left.includes(s));
  const why = saveBlocker(ed.name, ed.items) ?? (never.length ? outsideWords(never) : null), busy = ed.save.kind === "saving";
  const [near] = useState(() => goesWith([]));
  return {
    ed, have, why, busy, cannotSave: !!why || busy || !loaded, ideas: have.length ? goesWith(have) : near,
    bad: ed.items.filter((i) => i.state === "refused" || i.state === "error"),
    count: `${stocksWord(ed.t.accepted.length)}${ed.t.checking.length ? `, checking ${ed.t.checking.length}` : ""}`,
    note: (s: string) => { const i = ed.items.find((x) => x.symbol === s); return i?.state === "checking" || i?.state === "slow" ? "being checked" : i?.state === "accepted" ? (never.includes(s) ? "not for a rule" : null) : "not accepted"; },
  };
}
