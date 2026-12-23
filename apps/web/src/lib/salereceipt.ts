// "Sell everything" has a receipt of its own (audit 8, W8-7): which run it was for, the one key it is sent with, and when
// the server answered. It outlives the page and a reload, so while what became of a sale is not known, asking again sends
// the same command (kb_command queues a key once), never a second sale.
import { useSyncExternalStore } from "react";
import { newKey } from "./intentkey";

export interface SaleReceipt {
  /** the run on the screen when it was asked; null: no run could be read */ run: number | null;
  key: string; made: number;
  /** when the server answered (ms); null: no answer yet, or none came */ at: number | null;
}
const STORE = "kb.sale";
/** A sale asked without a known run stands for the run that is there now for this long only. */
const NO_RUN_MS = 60 * 60_000;
/** A sale nobody answered may still be on its way for this long (lib/writes ANSWER_MS, and some room). */
export const ON_ITS_WAY_MS = 60_000;

let raw: string | null = null, now: SaleReceipt | null = null;
const heard = new Set<() => void>();
/** The stored receipt, the same object until it changes. Read from the storage each time: another tab may have asked. */
function read(): SaleReceipt | null {
  try {
    const text = localStorage.getItem(STORE);
    if (text === raw) return now;
    raw = text;
    const r = JSON.parse(text ?? "null") as SaleReceipt | null;
    now = r && typeof r.key === "string" && typeof r.made === "number" ? r : null;
  } catch { /* storage blocked: what this page knows */ }
  return now;
}
function put(r: SaleReceipt | null) {
  now = r; raw = r && JSON.stringify(r);
  try { if (raw) localStorage.setItem(STORE, raw); else localStorage.removeItem(STORE); } catch { raw = null; /* storage blocked: it lasts this visit */ }
  heard.forEach((f) => f());
}
/** Is this receipt about the run on the screen? */
export const isFor = (r: SaleReceipt | null, run: number | null, ms = Date.now()): r is SaleReceipt =>
  !!r && (r.run === run || (r.run === null || run === null) && ms - r.made < NO_RUN_MS);

/** The key a sale of this run is sent with: the one it was asked with before, until that one is known to be over. */
export function saleKey(run: number | null): string {
  const r = read();
  if (isFor(r, run)) return r.key;
  const fresh = { run, key: newKey(), made: Date.now(), at: null };
  put(fresh);
  return fresh.key;
}
export function saleAnswered(key: string) { const r = read(); if (r?.key === key) put({ ...r, at: Date.now() }); }
export function saleOver() { if (read()) put(null); }
/** Over: the server's own list, read after the sale was answered (or long enough after it was sent), no longer has it. */
export const isOver = (r: SaleReceipt, readAt: number, listed: boolean) => !listed && readAt > (r.at ?? r.made + ON_ITS_WAY_MS);

const listen = (f: () => void) => { heard.add(f); return () => { heard.delete(f); }; };
export const useSale = () => useSyncExternalStore(listen, read, () => null);
/** Tests: as after a reload. */
