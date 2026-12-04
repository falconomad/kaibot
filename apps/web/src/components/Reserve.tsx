import { type ReactNode, useEffect, useRef, useState } from "react";

// Home's late blocks (owner, 4 Dec 2026): the cards above the pot chart that arrive after the first paint (the lazy
// "Since you last looked" and the notices, headlines and upcoming-earnings card of components/Lines.tsx) pushed the chart
// and everything under it down when they came in (133 px about 600 ms after the first paint at 390 px). Reserve holds
// their space from the first paint: the height this block had the last time, on a screen of this width, kept in
// localStorage; on a first visit `base`. Its content then fills the space instead of pushing the page down. Display only.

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

/** `id`: the block's name. `base`: the space to hold on a first visit (px). The wrapper is a column with the page's
 *  own gap, so the cards inside are spaced as they were as children of <main>; with nothing to hold and nothing in it,
 *  it takes no room and no gap (app.css .reserve). */
export function Reserve({ id, base = 0, children }: { id: string; base?: number; children: ReactNode }) {
  const width = typeof window === "undefined" ? 0 : window.innerWidth;
  const [min] = useState(() => reservedHeight(id, width) ?? base);
  const inner = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = inner.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    // with a `base`, the block is expected: 0 only means "not here yet" (or failed), never its height to hold next time
    const ro = new ResizeObserver(() => { const h = el.getBoundingClientRect().height; if (h > 0 || base === 0) keep(id, width, h); });
    ro.observe(el);
    return () => ro.disconnect();
  }, [id, width, base]);
  return (
    <div className="reserve" data-reserve={id} style={min > 0 ? { minHeight: min } : undefined}>
      <div className="reserve-in" ref={inner}>{children}</div>
    </div>
  );
}
