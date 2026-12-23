// Rules that are not saved yet, kept on this device only: the builder writes one after every change, the
// Rules page lists them ("Not finished: 4 of 12 steps"). A draft trades nothing and is in no database.
import { useSyncExternalStore } from "react";
import type { Settings } from "../custom/contract";
import type { StepId } from "./model";

/** `id` and `base`: the saved rule it changes and the version it started from; null for a new rule. `seen`: how many of the
 *  steps were opened. */
export interface Draft { key: string; id: number | null; base: number | null; name: string | null; settings: Settings; step: StepId; seen: number; at: string }

const KEY = "kb.builder.drafts.v1", MAX = 20;
/** Where the drafts are kept: the browser's own storage; the phone app gives its own (`setDraftStore`). */
export type DraftStore = Pick<Storage, "getItem" | "setItem">;
let store: () => DraftStore = () => localStorage;
/** @public the phone app gives its storage here */
export const setDraftStore = (s: DraftStore) => { store = () => s; cache = null; };
let cache: Draft[] | null = null;
const heard = new Set<() => void>();
const isDraft = (x: unknown): x is Draft => { const d = x as Draft | null; return !!d && typeof d === "object" && typeof d.key === "string" && !!d.settings && typeof d.settings === "object" && typeof d.step === "string"; };

export function drafts(): Draft[] {
  if (cache) return cache;
  try { const raw = JSON.parse(store().getItem(KEY) ?? "[]") as unknown; cache = Array.isArray(raw) ? raw.filter(isDraft) : []; } catch { cache = []; }
  return cache;
}
function write(next: Draft[]) {
  cache = next.slice(0, MAX);
  try { store().setItem(KEY, JSON.stringify(cache)); } catch { /* private mode or full: the draft stays on screen only */ }
  heard.forEach((f) => f());
}
export const draftOf = (key: string) => drafts().find((d) => d.key === key) ?? null;
export const keepDraft = (d: Omit<Draft, "at">, now = new Date()) => write([{ ...d, at: now.toISOString() }, ...drafts().filter((x) => x.key !== d.key)]);
export const dropDraft = (key: string) => { if (drafts().some((d) => d.key === key)) write(drafts().filter((d) => d.key !== key)); };
/** Tests: read the device again. @internal */
export const forgetDrafts = () => { cache = null; };
/** The draft that changes a saved rule. */
export const editKey = (id: number) => `rule-${id}`;
export const useDrafts = () => useSyncExternalStore((f) => { heard.add(f); return () => heard.delete(f); }, drafts, drafts);
