// Which stocks a Custom profile trades (#1914, profiles_v1.md 3.7): the S&P 500, some of its sectors, one of the
// owner's lists, or stocks picked one by one, minus an exclude list. Pure: the picker's state, its live count, its
// limits (the contract's ranges, checked before the server refuses) and the settings it saves.
import type { Capabilities, Settings } from "./contract";
import sectorFile from "../../data/sector_lists.json";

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
const SP_SET = new Set(SP500);

/** The contract's limits (0103): sectors 1-11, picked 1-50, exclude 0-100. */
export const MAX_PICKED = 50, MAX_EXCLUDE = 100;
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

/** Why Done is disabled, in words, or null. */
export function blocker(u: Universe, lists: ListRef[]): string | null {
  if (u.mode === "list" && !lists.some((l) => l.id === u.listId)) return "Pick one of your lists.";
  if (count(u, lists) === 0) return "0 stocks: pick at least one";
  if (u.mode === "picked" && u.picked.length > MAX_PICKED) return `At most ${MAX_PICKED} picked stocks.`;
  if (u.exclude.length > MAX_EXCLUDE) return `At most ${MAX_EXCLUDE} excluded stocks.`;
  return null;
}

export const inSp500 = (s: string) => SP_SET.has(s);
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

/** "the S&P 500 minus 3", "Energy", "2 of 11 sectors", "your list", "stocks picked one by one" */
export function universeSay(u: Universe, lists: ListRef[] = []): string {
  if (u.mode === "sp500") return `the S&P\u00a0500${u.exclude.length ? ` minus ${u.exclude.length}` : ""}`;
  if (u.mode === "sectors") return u.sectors.length === 1 ? sectorName(u.sectors[0]) : `${u.sectors.length} of 11 sectors`;
  if (u.mode === "list") { const l = lists.find((x) => x.id === u.listId); return l ? `my list “${l.name}”` : "my list"; }
  return "stocks picked one by one";
}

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
