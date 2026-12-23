// What was sent from the two controls, kept beside the page (audit 8, W8-7): "Sell everything" has a receipt with its run,
// its key and when the server answered; a pause or resume has one too. Both outlive the page and a reload, and are shared
// by Safety and by what stands in for it. While what became of a sale is not known, asking again sends the same command
// (kb_command queues a key once); after AGAIN_MS it may be sent again with a new key, because an emergency must never wait
// for a page that cannot read. By engine/commands.py a second sale finds nothing to do once the run has ended.
import { useEffect, useState, useSyncExternalStore } from "react";
import { clock } from "./fmt";
import { intentKeys, newKey } from "./intentkey";

export interface SaleReceipt {
  /** the run on the screen when it was asked; null: no run could be read */ run: number | null;
  key: string; made: number;
  /** when the server answered (ms); null: no answer yet, or none came */ at: number | null;
}
export interface PauseReceipt { run: number | null; kind: "pause" | "resume"; at: number }
/** So long a command that was sent stands for an answer the page does not have. */
export const AGAIN_MS = 2 * 60_000;
/** A sale nobody answered may still be on its way for this long (lib/writes ANSWER_MS, and some room). */
const ON_ITS_WAY_MS = 60_000;

const heard = new Set<() => void>();
const listen = (f: () => void) => { heard.add(f); return () => { heard.delete(f); }; };
/** One stored value: the same object until it changes. Read from the storage each time, another tab may have written it. */
function kept<T>(name: string, good: (x: T) => boolean) {
  let raw: string | null = null, now: T | null = null;
  const read = (): T | null => {
    try {
      const text = localStorage.getItem(name);
      if (text === raw) return now;
      raw = text;
      const x = JSON.parse(text ?? "null") as T | null;
      now = x && good(x) ? x : null;
    } catch { /* storage blocked: what this page knows */ }
    return now;
  };
  const put = (x: T | null) => {
    now = x; raw = x && JSON.stringify(x);
    try { if (raw) localStorage.setItem(name, raw); else localStorage.removeItem(name); } catch { raw = null; /* storage blocked: it lasts this visit */ }
    heard.forEach((f) => f());
  };
  return { read, put };
}
const sales = kept<SaleReceipt>("kb.sale", (r) => typeof r.key === "string" && typeof r.made === "number");
const pauses = kept<PauseReceipt>("kb.pause", (r) => typeof r.at === "number" && (r.kind === "pause" || r.kind === "resume"));

/** Is it about the run on the screen? One without a known run (there or here) stands for it for AGAIN_MS only, so a sale of
 *  an earlier run never holds this one's back. */
export const isFor = <R extends { run: number | null }>(r: R | null, run: number | null, since: (r: R) => number): r is R =>
  !!r && (r.run !== null && run !== null ? r.run === run : Date.now() - since(r) < AGAIN_MS);
const sinceSale = (r: SaleReceipt) => r.at ?? r.made;
export const saleFor = (r: SaleReceipt | null, run: number | null) => (isFor(r, run, sinceSale) ? r : null);
/** Sent, and nothing known of it for so long that it may be sent again. */
export const isStale = (r: SaleReceipt) => Date.now() - sinceSale(r) >= AGAIN_MS;

/** Said in the question when it may be the second sale. */
export const saleAgain = (at: number) => `Sell everything was already sent at ${clock(new Date(at).toISOString())}, and what became of it is not known. If a new run was started since, this ends that one.`;
/** The same where no run is known: any sale of the last day that nothing was heard of. */
const askedBefore = (r: SaleReceipt | null) => (r?.at && isStale(r) && Date.now() - r.at < 24 * 60 * 60_000 ? saleAgain(r.at) : null);

/** Sales on their way now: their receipt is never cleared. */
let flying = 0;
/** Send a sale of this run with its key: the one it was asked with before, or a new one once that is too long ago. */
export async function sendSale<T>(run: number | null, call: (key: string) => Promise<T>): Promise<T> {
  const before = saleFor(sales.read(), run);
  const r = before && !isStale(before) ? before : { run, key: newKey(), made: Date.now(), at: null };
  if (r !== before) sales.put(r);
  flying++;
  try {
    const answer = await call(r.key);
    sales.put({ ...r, at: Date.now() });
    return answer;
  } finally { flying--; }
}
export function saleOver() { if (!flying && sales.read()) sales.put(null); }
/** Over: the server's own list, asked for after the sale was answered (or long enough after it was sent), no longer has it. */
export const isOver = (r: SaleReceipt, readFrom: number, listed: boolean) => !flying && !listed && readFrom > (r.at ?? r.made + ON_ITS_WAY_MS);
export const useSale = () => useSyncExternalStore(listen, sales.read, () => null);

/** The keys of a pause and a resume. A retry of the same wish within a minute keeps its key; the opposite wish, an answer or
 *  a change of the run's state ends it, so a later pause is never taken for the repeat of an old one. */
const pauseKeys = intentKeys(newKey, 60_000);
export const newWish = () => { pauseKeys.done("pause"); pauseKeys.done("resume"); };
export async function sendPause<T>(run: number | null, kind: "pause" | "resume", call: (key: string) => Promise<T>): Promise<T> {
  pauseKeys.done(kind === "pause" ? "resume" : "pause");
  const answer = await call(pauseKeys.key(kind));
  pauseKeys.done(kind);
  pauses.put({ run, kind, at: Date.now() });
  return answer;
}
export const usePause = () => useSyncExternalStore(listen, pauses.read, () => null);
export const pauseFor = (r: PauseReceipt | null, run: number | null) => (isFor(r, run, (x) => x.at) ? r : null);

/** What stands in for Safety: what was sent in the last two minutes, and what to say in the question of an earlier sale. */
export function useStandInSent(run: number | null): { pause: boolean; sale: boolean; before: string | null } {
  const p = pauseFor(usePause(), run), last = useSale(), s = saleFor(last, run), [, again] = useState(0);
  const pause = p?.kind === "pause" && Date.now() - p.at < AGAIN_MS, sale = !!s?.at && !isStale(s), any = pause || sale;
  useEffect(() => {
    if (!any) return;
    const id = setInterval(() => again((n) => n + 1), 5_000);
    return () => clearInterval(id);
  }, [any]);
  return { pause, sale, before: askedBefore(last) };
}
