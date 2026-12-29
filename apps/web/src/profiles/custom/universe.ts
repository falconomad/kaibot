// Which stocks a Custom profile trades (#1914, profiles_v1.md 3.7): the S&P 500, some of its sectors, one of the
// owner's lists, or stocks picked one by one, minus an exclude list. Pure: the picker's state, its live count, its
// limits (the contract's ranges, checked before the server refuses) and the settings it saves.
import type { Capabilities, Settings } from "./contract";
import sectorFile from "../../data/sector_lists.json";
import { NAME } from "../../brand/brand";
import { listWords } from "../../lib/tickers";

export type Mode = "sp500" | "sectors" | "list" | "picked";
export interface Universe { mode: Mode; sectors: string[]; listId: number | null; picked: string[]; exclude: string[] }
export interface ListRef { id: number; name: string; size: number; symbols?: string[] }

/** Words on the chips (the prototype's), in its order. The ETF code is what the server stores. */
export const SECTOR_WORDS: [code: string, name: string][] = [
  ["XLK", "Technology"], ["XLV", "Health care"], ["XLE", "Energy"], ["XLF", "Financials"], ["XLI", "Industrials"], ["XLP", "Consumer staples"],
  ["XLU", "Utilities"], ["XLB", "Materials"], ["XLRE", "Real estate"], ["XLC", "Communication"], ["XLY", "Consumer discretionary"],
];
const FILE = (sectorFile as { sectors: Record<string, { label: string; symbols: string[] }> }).sectors;
export const SECTOR_SYMBOLS: Record<string, string[]> = Object.fromEntries(SECTOR_WORDS.map(([c]) => [c, FILE[c]?.symbols ?? []]));
export const SP500: string[] = Object.values(SECTOR_SYMBOLS).flat();
const TRADED = new Set(SP500);
/** The stocks a rule cannot have: the server refuses a list that holds one (0119, kaibot.profile_stock; lib/sectorlists.test.ts). */
export const outside = (symbols: string[]) => symbols.filter((s) => !TRADED.has(s));
export const outsideWords = (out: string[]) => `${NAME} does not trade ${listWords(out)}: a rule takes S&P 500 stocks only, one share class of each company. Take ${out.length === 1 ? "it" : "them"} off: a rule with ${out.length === 1 ? "it" : "them"} cannot be saved.`;

/** The contract's limits (0103): sectors 1-11, picked 1-50, exclude 0-100. */
export const MAX_EXCLUDE = 100;
export const TICKER = /^[A-Z]{1,5}([.][A-Z])?$/;

const arr = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
export function fromSettings(eff: Settings): Universe {
  const m = eff.universe;
  return { mode: m === "sectors" || m === "list" || m === "picked" ? m : "sp500", sectors: arr(eff.universe_sectors),
    listId: typeof eff.universe_list_id === "number" ? eff.universe_list_id : null, picked: arr(eff.universe_symbols), exclude: arr(eff.universe_exclude) };
}

/** The settings to save: the mode's own field, the others back to Kaibo default's (so nothing stale is kept). */
export function toSettings(u: Universe): Settings {
  return { universe: u.mode, universe_sectors: u.mode === "sectors" ? u.sectors : [], universe_list_id: u.mode === "list" ? u.listId : null,
    universe_symbols: u.mode === "picked" ? u.picked : [], universe_exclude: u.exclude };
}

/** The lists as a saved rule trades them: its own list with the stocks copied at the save (0119), under a name that says when
 *  the list is another one now or is gone. `known`: the lists were read. */
export function asSaved(eff: Settings, lists: ListRef[], known: boolean): ListRef[] {
  const u = fromSettings(eff);
  if (u.mode !== "list" || u.listId === null || !u.picked.length) return lists;
  const l = lists.find((x) => x.id === u.listId), changed = !!l?.symbols && [...l.symbols].sort().join() !== [...u.picked].sort().join();
  const name = l ? `${l.name}${changed ? ", as it was when you saved" : ""}` : known ? "a list you deleted since" : "your list";
  return [...lists.filter((x) => x !== l), { id: u.listId, name, size: u.picked.length, symbols: u.picked }];
}

/** The stocks before the exclude list, when the device knows them (a list's members may not be known: null). */
export function base(u: Universe, lists: ListRef[]): string[] | null {
  switch (u.mode) {
    case "sp500": return SP500;
    case "sectors": return u.sectors.flatMap((c) => SECTOR_SYMBOLS[c] ?? []);
    case "picked": return u.picked;
    case "list": { const l = lists.find((x) => x.id === u.listId); return l?.symbols ?? null; }
  }
}

/** The live count: the stocks the profile may buy, after the exclude list. */
export function count(u: Universe, lists: ListRef[]): number {
  const b = base(u, lists);
  if (b) { const ex = new Set(u.exclude); return b.filter((s) => !ex.has(s)).length; }
  const l = lists.find((x) => x.id === u.listId);
  return l ? Math.max(0, l.size - u.exclude.length) : 0;
}

export const sectorName = (code: string) => SECTOR_WORDS.find(([c]) => c === code)?.[1] ?? code;

/** "S&P 500 minus 3", "2 sectors", "Your list", "12 picked stocks" with the count: "497 stocks". */
export const stocksWord = (n: number) => `${n} stock${n === 1 ? "" : "s"}`;

/** The sectors shown as picked: all of them for the whole S&P 500. */
export const pickedSectors = (u: Universe): string[] => (u.mode === "sp500" ? SECTOR_WORDS.map(([c]) => c) : u.mode === "sectors" ? u.sectors : []);

/** A tap on a sector bubble (INTERACTIONS.md, Custom wizard step 1): in or out of the picked sectors; all eleven is the
 *  whole S&P 500; from a list or picked stocks, the tapped sector alone. */
export function tapSector(u: Universe, code: string): Universe {
  const cur = pickedSectors(u);
  const next = u.mode === "sp500" || u.mode === "sectors" ? (cur.includes(code) ? cur.filter((c) => c !== code) : [...cur, code]) : [code];
  return next.length === SECTOR_WORDS.length ? { ...u, mode: "sp500", sectors: [] } : { ...u, mode: "sectors", sectors: next };
}

/** A sector's stocks after the exclude list ("Energy shows 18" with XOM, CVX and OXY left out). */
export const sectorCount = (code: string, exclude: string[]) => { const ex = new Set(exclude); return (SECTOR_SYMBOLS[code] ?? []).filter((s) => !ex.has(s)).length; };

export interface Ways { sectors: boolean; list: boolean; picked: boolean; exclude: boolean }
/** The ways to choose that the engine reads now: the mode is one of the server's options for `universe` and its own
 *  field is live (#1953 opens the S&P 500 and sectors first; lists and picked stocks come later). A closed way is never
 *  offered, so no save is refused for it. */
export function waysOpen(caps: Capabilities): Ways {
  const f = (k: string) => caps.fields.find((x) => x.key === k);
  const opts = f("universe")?.options ?? [];
  const live = (k: string) => !!f(k)?.live;
  return { sectors: opts.includes("sectors") && live("universe_sectors"), list: opts.includes("list") && live("universe_list_id"),
    picked: opts.includes("picked") && live("universe_symbols"), exclude: live("universe_exclude") };
}
