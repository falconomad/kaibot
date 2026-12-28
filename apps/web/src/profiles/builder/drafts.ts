// Rules that are not saved yet, kept on this device only: the builder writes one after every change, the
// Rules page lists them ("Not finished: 4 of 12 steps"). A draft trades nothing and is in no database.
import { useSyncExternalStore } from "react";
import type { Settings } from "../custom/contract";
import type { Sent } from "../custom/useCustom";
import type { StepId } from "./model";

/** `id` and `base`: the saved rule it changes and the version it started from; null for a new rule. `seen`: how many of the
 *  steps were opened. `from`: the older version its changes were made to. `sent`: its save, while the answer is out.
 *  `missed`: what the start asked for and this server cannot do yet, in words. `left`: figures of an idea that were not taken
 *  over. `list`: the stock list being made or changed on step 1, until it is saved. */
export interface ListDraft { /** the saved list it changes; null for a new one */ edit: string | null; name: string; symbols: string[]; /** its editor is open */ open: boolean }
export interface Draft { key: string; id: number | null; base: number | null; name: string | null; settings: Settings; step: StepId; seen: number; at: string; from?: number | null; sent?: Sent | null; missed?: string[]; left?: string[]; /** made from an old rule card, which sold by place only (R40-WEB-3) */ card?: boolean; list?: ListDraft | null }

const KEY = "kb.builder.drafts.v1", MAX = 20;
/** Where the drafts are kept: the browser's own storage; the phone app gives its own (`setDraftStore`). */
export type DraftStore = Pick<Storage, "getItem" | "setItem">;
let store: () => DraftStore = () => localStorage;
/** @public the phone app gives its storage here */
export const setDraftStore = (s: DraftStore) => { store = () => s; cache = null; };
/** `unkept`: this device keeps nothing (private mode, full), so what is in memory is all there is. */
let cache: Draft[] | null = null, unkept = false;
const heard = new Set<() => void>();
const isDraft = (x: unknown): x is Draft => { const d = x as Draft | null; return !!d && typeof d === "object" && typeof d.key === "string" && !!d.settings && typeof d.settings === "object" && typeof d.step === "string"; };

export function drafts(): Draft[] {
  if (cache) return cache;
  try { const raw = JSON.parse(store().getItem(KEY) ?? "[]") as unknown; cache = Array.isArray(raw) ? raw.filter(isDraft) : []; } catch { cache = []; }
  return cache;
}
/** Another tab may have written since: the device is read again before every change, so no tab puts an old list back. */
const fresh = (): Draft[] => { if (!unkept) cache = null; return drafts(); };
function write(next: Draft[]) {
  cache = next.slice(0, MAX);
  try { store().setItem(KEY, JSON.stringify(cache)); unkept = false; } catch { unkept = true; /* the draft stays on screen only */ }
  heard.forEach((f) => f());
}
export const draftOf = (key: string) => drafts().find((d) => d.key === key) ?? null;
export const keepDraft = (d: Omit<Draft, "at">, now = new Date()) => write([{ ...d, at: now.toISOString() }, ...fresh().filter((x) => x.key !== d.key)]);
export const dropDraft = (key: string) => { if (fresh().some((d) => d.key === key)) write(drafts().filter((d) => d.key !== key)); };
/** The rules that finished drafts became: the steps of a saved draft stay in the browser's history (Back). */
const DONE = "kb.builder.done.v1";
const became = (): [key: string, id: number][] => { try { const x = JSON.parse(store().getItem(DONE) ?? "[]") as unknown; return Array.isArray(x) ? x : []; } catch { return []; } };
export const finishDraft = (key: string, id: number) => { try { store().setItem(DONE, JSON.stringify([[key, id], ...became().filter((x) => x[0] !== key)].slice(0, MAX))); } catch { /* nothing is kept on this device */ } };
export const finishedAs = (key: string): number | null => (draftNow(key) ? null : became().find((x) => x[0] === key)?.[1] ?? null);
/** The draft as it is on the device now, also after a change in another tab. */
export const draftNow = (key: string) => fresh().find((d) => d.key === key) ?? null;
/** Tests: read the device again. @internal */
export const forgetDrafts = () => { cache = null; unkept = false; };
/** The draft that changes a saved rule. */
export const editKey = (id: number) => `rule-${id}`;
/** A change in another tab. The phone app has no other tab. */
const elsewhere = (e: StorageEvent) => { if (e.key === KEY || e.key === null) { cache = null; heard.forEach((f) => f()); } };
if (typeof window !== "undefined" && typeof window.addEventListener === "function") window.addEventListener("storage", elsewhere);
export const useDrafts = () => useSyncExternalStore((f) => { heard.add(f); return () => heard.delete(f); }, drafts, drafts);
