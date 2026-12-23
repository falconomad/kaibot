import { type ReactNode, createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";

// Home's late blocks (owner, 4 Dec 2026): the cards above the pot chart that arrive after the first paint (the lazy
// "Since you last looked" and the notices, headlines and upcoming-earnings card of components/Lines.tsx) pushed the chart
// and everything under it down when they came in (133 px about 600 ms after the first paint at 390 px). Reserve holds
// their space from the first paint: the height this block had the last time, on a screen of this width, kept in
// localStorage; on a first visit `base`. Its content then fills the space instead of pushing the page down. Display only.
//
// The space is held only while something inside is still on its way (useHold, Holding). Once every answer is in, the
// block is as tall as what it shows: a visit with one line after a visit with five left some 300 px empty (owner,
// 23 Dec 2026).

const HoldContext = createContext<(() => () => void) | null>(null);

/** Keep the block's space while `waiting` (this part's first answer is on its way). Outside a Reserve it does nothing. */
export function useHold(waiting: boolean) {
  const hold = useContext(HoldContext);
  useLayoutEffect(() => (waiting && hold ? hold() : undefined), [waiting, hold]);
}

/** The Suspense fallback inside a Reserve: nothing to see, the space stays held while the file loads. */
export function Holding() { useHold(true); return null; }

/** The block's last height on this screen width, or undefined (never measured, or storage refused). */
export function reservedHeight(id: string, width: number, store: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): number | undefined {
  try {
    const v = store?.getItem(`kb.reserve.${id}.${width}`);
    if (v === null || v === undefined) return undefined;
    const n = Number(v);
    return Number.isFinite(n) && n >= 0 && n < 4000 ? n : undefined;
  } catch { return undefined; }
}

function keep(id: string, width: number, h: number) {
  try { globalThis.localStorage?.setItem(`kb.reserve.${id}.${width}`, String(Math.round(h))); } catch { /* this page only */ }
}

/** `id`: the block's name. `base`: the space to hold on a first visit (px, or px for a screen width). The wrapper is a column with the page's
 *  own gap, so the cards inside are spaced as they were as children of <main>; with nothing to hold and nothing in it,
 *  it takes no room and no gap (app.css .reserve). */
export function Reserve({ id, base: b = 0, children }: { id: string; base?: number | ((width: number) => number); children: ReactNode }) {
  const width = typeof window === "undefined" ? 0 : window.innerWidth;
  const base = typeof b === "function" ? b(width) : b;
  const [min] = useState(() => reservedHeight(id, width) ?? base);
  const inner = useRef<HTMLDivElement>(null);
  // how many parts inside are waiting; null until the first one says so
  const [waiting, setWaiting] = useState<number | null>(null);
  const [hold] = useState(() => () => { setWaiting((n) => (n ?? 0) + 1); return () => setWaiting((n) => (n ?? 1) - 1); });
  const held = waiting !== 0 && min > 0;
  useEffect(() => {
    const el = inner.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    // with a `base`, the block is expected: 0 only means "not here yet" (or failed), never its height to hold next time
    const ro = new ResizeObserver(() => { const h = el.getBoundingClientRect().height; if (h > 0 || base === 0) keep(id, width, h); });
    ro.observe(el);
    return () => ro.disconnect();
  }, [id, width, base]);
  return (
    <div className="reserve" data-reserve={id} data-held={held || undefined} style={held ? { minHeight: min } : undefined}>
      <HoldContext.Provider value={hold}><div className="reserve-in" ref={inner}>{children}</div></HoldContext.Provider>
    </div>
  );
}
