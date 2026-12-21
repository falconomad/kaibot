// P7-19 (#1678): the app measures itself on the owner's own device, with nothing sent anywhere. Each start of the app
// keeps its numbers in this device's storage (the last 20): when the pot was on the screen with the server's figures,
// the largest paint (LCP), the layout shift (CLS) and the slowest response to a tap (the longest event, as INP does).
// Settings > This device shows a summary. Sending them to Vercel Speed Insights or our own endpoint is a later choice
// (an outside service or a new table); this keeps the numbers on the phone where they are measured.
// Started lazily after the first screen (main.tsx), so it costs the first load nothing; the browser keeps the paint,
// shift and event entries from before that (buffered observers).

import { POT_MARK } from "./potmark";
const KEY = "kb.vitals";
const MAX = 20;

export interface Start { at: number; pot: number | null; lcp: number | null; cls: number; inp: number | null }

type Store = Pick<Storage, "getItem" | "setItem">;
const store = (): Store | undefined => { try { return window.localStorage; } catch { return undefined; } };

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0;

export function readStarts(s: Store | undefined = store()): Start[] {
  try {
    const v = JSON.parse(s?.getItem(KEY) ?? "[]") as unknown;
    return Array.isArray(v) ? v.filter((x): x is Start => !!x && typeof x === "object" && finite((x as Start).at) && finite((x as Start).cls)) : [];
  } catch { return []; }
}

export function keepStart(st: Start, s: Store | undefined = store()): void {
  try { s?.setItem(KEY, JSON.stringify([...readStarts(s), st].slice(-MAX))); } catch { /* full or blocked: not kept */ }
}

const median = (xs: number[]) => { const a = [...xs].sort((x, y) => x - y); const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
const sec = (ms: number) => `${(ms / 1000).toFixed(1)} s`;

/** The lines for Settings, or null before the first start was kept. Plain words, the slowest beside the usual. */
export function speedLines(starts: Start[]): string[] | null {
  if (!starts.length) return null;
  const pots = starts.map((s) => s.pot).filter(finite);
  const lcps = starts.map((s) => s.lcp).filter(finite);
  const taps = starts.map((s) => s.inp).filter(finite);
  const out = [`Last ${starts.length} start${starts.length === 1 ? "" : "s"} of the app on this device.`];
  if (pots.length) out.push(`The pot on screen: usually ${sec(median(pots))}, slowest ${sec(Math.max(...pots))}.`);
  if (lcps.length) out.push(`The page drawn (largest paint): usually ${sec(median(lcps))}.`);
  out.push(`Movement while loading: ${Math.max(...starts.map((s) => s.cls)) < 0.1 ? "small" : "noticeable"} (largest ${Math.max(...starts.map((s) => s.cls)).toFixed(2)}; under 0.10 is good).`);
  if (taps.length) out.push(`Slowest answer to a tap: ${Math.round(Math.max(...taps))} ms (under 200 ms is good).`);
  return out;
}

let started = false;
/** Watch this start's numbers and keep them when the page is hidden or left (once). */
export function startVitals(w: Window = window): void {
  if (started || typeof PerformanceObserver === "undefined") return;
  started = true;
  let lcp: number | null = null, cls = 0, inp: number | null = null, kept = false;
  const watch = (type: string, on: (e: PerformanceEntry) => void, extra: Record<string, unknown> = {}) => {
    try { new PerformanceObserver((l) => l.getEntries().forEach(on)).observe({ type, buffered: true, ...extra } as PerformanceObserverInit); }
    catch { /* this browser does not report it */ }
  };
  watch("largest-contentful-paint", (e) => { lcp = e.startTime; });
  watch("layout-shift", (e) => { const s = e as PerformanceEntry & { value: number; hadRecentInput: boolean }; if (!s.hadRecentInput) cls += s.value; });
  watch("event", (e) => { inp = Math.max(inp ?? 0, e.duration); }, { durationThreshold: 40 });
  const keep = () => {
    if (kept) return;
    kept = true;
    const pot = performance.getEntriesByName(POT_MARK)[0]?.startTime ?? null;
    keepStart({ at: Date.now(), pot, lcp, cls: Math.round(cls * 1000) / 1000, inp });
  };
  w.addEventListener("pagehide", keep);
  w.document.addEventListener("visibilitychange", () => { if (w.document.visibilityState === "hidden") keep(); });
}
