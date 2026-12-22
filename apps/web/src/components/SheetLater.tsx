// The bottom sheet for what is in the first load (the shell, the experiment's badge): its code (components/Sheet.tsx, the
// drag, the focus) is fetched at the first idle moment, or at the first tap when that comes sooner, not before the first
// screen. If it cannot be fetched, the same words open in a plain panel: a tap is never without an answer.
import { createElement, useEffect, useRef, useState, type ComponentProps } from "react";
import { createPortal } from "react-dom";
import { importWithRetry } from "../lib/prefetch";
import type { Sheet as RealSheet } from "./Sheet";

let real: typeof RealSheet | null = null;
export const loadSheet = () => importWithRetry(() => import("./Sheet")).then((m) => { real = m.Sheet; });

export function Sheet(p: ComponentProps<typeof RealSheet>) {
  const [failed, setFailed] = useState(false);
  const [, loaded] = useState(0);
  const used = useRef(false);
  if (p.open) used.current = true;
  useEffect(() => { if (p.open && !real) void loadSheet().then(() => loaded(1), () => setFailed(true)); }, [p.open]);
  if (!used.current) return null;
  if (real) return createElement(real, p);
  if (!failed || !p.open) return null;
  return createPortal(
    <div className="sheet-root" onKeyDown={(e) => { if (e.key === "Escape") p.onClose(); }}>
      <div className="sheet-scrim" onClick={p.onClose} aria-hidden="true" />
      <div className="sheet" role="dialog" aria-modal="true">
        <div className="sheet-head"><h2 className="sheet-title">{p.title}</h2><button type="button" autoFocus onClick={p.onClose}>Close</button></div>
        <div className="sheet-body">{p.children}</div>
      </div>
    </div>, document.body);
}
