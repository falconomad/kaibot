// P7-2 (#1633; owner's decision, 17 Dec 2026): the app opens on the last visit's figures, always labelled with their
// time ("as of 21:50 · updating"), and replaces them as soon as the fresh answers land. This amends the older rule "never
// show a stored figure" to "never show a stored figure without its time, and never as live". The rules here:
// - only the owner's own figures: written only while the cache holds `true` for that account's ownership check, read
//   only for the same account id, and deleted at sign-out or when the account changes (lib/session.ts);
// - small and dated: the run list, and for the run shown last its overview, book and pot line; never live prices
//   (/api/marks, the price stream), never anything older than 24 hours, never without the time the overview was read;
// - display only: the snapshot is never put into the query cache. The shell hands it to Home as placeholder figures; the
//   header's trading chip, the halt bar, the limit meters and every other page (Safety's Pause and Sell everything
//   among them) wait for live answers (components/Shell.tsx).
import type { QueryClient } from "@tanstack/react-query";
import type { Overview, Run } from "./api";
import type { Book, SeriesPoint } from "./book";

export const SNAP_KEY = "kb.snap.v1";
export const SNAP_MAX_AGE_MS = 24 * 60 * 60 * 1000;
/** A snapshot is written at most this often while answers keep arriving (the overview polls every 5 s). */
export const SNAP_EVERY_MS = 15_000;
const MAX_BYTES = 1_500_000;

export type Snapshot = {
  v: 1; uid: string; /** when the overview in it was read (ms) */ at: number;
  runs: Run[]; runId: number; overview: Overview; book?: Book | null; series?: SeriesPoint[] | null;
};

const get = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };

/** The stored snapshot for this account, if it is this account's and not older than 24 hours. */
export function readSnapshot(uid: string | null | undefined, now = Date.now()): Snapshot | null {
  if (!uid) return null;
  try {
    const s = JSON.parse(get(SNAP_KEY) ?? "null") as Snapshot | null;
    if (!s || s.v !== 1 || s.uid !== uid || !Number.isFinite(s.at) || !Array.isArray(s.runs) || !s.overview) return null;
    if (now - s.at > SNAP_MAX_AGE_MS || s.at > now + 60_000) return null;
    return s;
  } catch { return null; }
}

export function clearSnapshot(): void {
  try { localStorage.removeItem(SNAP_KEY); } catch { /* blocked storage: nothing was kept */ }
}

/** The account whose ownership check answered `true` in this cache, if exactly one did. */
function ownerId(qc: QueryClient): string | null {
  const yes = qc.getQueryCache().findAll({ queryKey: ["owner"] })
    .filter((q) => q.state.data === true && typeof q.queryKey[1] === "string");
  return yes.length === 1 ? (yes[0].queryKey[1] as string) : null;
}

/** What would be stored now: the owner's runs, and the overview, book and line of the run whose overview came last. */
export function takeSnapshot(qc: QueryClient, runId: number | null): Snapshot | null {
  const uid = ownerId(qc);
  if (!uid || runId === null) return null;
  const runs = qc.getQueryData<Run[]>(["runs"]);
  const o = qc.getQueryState<Overview>(["overview", runId]);
  if (!runs?.some((r) => r.id === runId) || !o?.data || !o.dataUpdatedAt) return null;
  return { v: 1, uid, at: o.dataUpdatedAt, runs, runId, overview: o.data,
    book: qc.getQueryData<Book | null>(["book", runId]) ?? null, series: qc.getQueryData<SeriesPoint[] | null>(["equity_series", runId]) ?? null };
}

/** Keep the snapshot up to date from the cache's answers (at most every 15 s, and when the app is hidden). `onHide`: how
 *  the phone app says that it goes to the background; a browser says so itself. */
export function keepSnapshot(qc: QueryClient, every = SNAP_EVERY_MS, onHide?: (flush: () => void) => () => void): () => void {
  let runId: number | null = null;
  let last = 0;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const write = () => {
    timer = null;
    const s = takeSnapshot(qc, runId);
    if (!s) return;
    last = Date.now();
    try {
      const json = JSON.stringify(s);
      if (json.length <= MAX_BYTES) localStorage.setItem(SNAP_KEY, json);
    } catch { /* storage full or blocked: the next start simply waits for the network */ }
  };
  const unsub = qc.getQueryCache().subscribe((e) => {
    if (e.type !== "updated" || e.action.type !== "success") return;
    const [k, id] = e.query.queryKey as [string, unknown];
    if (k === "overview" && typeof id === "number") runId = id;
    if (!["overview", "book", "equity_series", "runs", "owner"].includes(k)) return;
    if (timer) return;
    timer = setTimeout(write, Math.max(0, last + every - Date.now()));
  });
  const flush = () => { if (timer) { clearTimeout(timer); write(); } };
  const hidden = () => { if (document.visibilityState === "hidden") flush(); };
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", hidden);
  if (typeof window !== "undefined" && window.addEventListener) window.addEventListener("pagehide", flush);
  const unhide = onHide?.(flush);
  return () => {
    unsub(); unhide?.();
    if (timer) clearTimeout(timer);
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", hidden);
    if (typeof window !== "undefined" && window.removeEventListener) window.removeEventListener("pagehide", flush);
  };
}

/** "21:50" on this device's clock. */
export const asOfTime = (ms: number) => new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(ms);

/** The line shown with stored figures: never a stored figure without its time. */
export const asOfLine = (ms: number, online: boolean) => (online ? `as of ${asOfTime(ms)} · updating` : `offline · as of ${asOfTime(ms)}`);
