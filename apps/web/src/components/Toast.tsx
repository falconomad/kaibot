// D7-19 (#1680, docs/design/polish_p3_v5.md "Toast and optimistic updates"): one line that says what just happened,
// in the past tense, with an optional Undo. One at a time (a new one replaces the shown one); 3 s, 6 s with an action,
// and it waits while a pointer or focus is on it. It sits in a polite live region that is in the page from the start, so
// the words are read. Escape or a swipe down dismisses it.
//
// What may use it before the server has answered (optimistic): list edits (add or remove a ticker, rename, delete, with
// Undo for 6 s before the change is sent), the rule builder's draft fields, and the theme and motion switches. Never
// Pause buying, Sell everything, a level change, freezing or testing a rule, starting a run, or any engine command:
// their confirmation stays at the control, and a toast may only repeat it after the server has answered.
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import "./toast.css";

export interface ToastAction { label: string; run: () => void }
export interface ToastItem { id: number; text: string; action?: ToastAction }

export const TOAST_MS = 3000, TOAST_ACTION_MS = 6000;

let current: ToastItem | null = null;
let seq = 0;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

/** Show a toast; it replaces the one shown. Returns its id (for dismissToast). */
export function toast(text: string, action?: ToastAction): number {
  current = { id: ++seq, text, action };
  emit();
  return current.id;
}
/** Take the toast away (only that one, if an id is given). */
export function dismissToast(id?: number): void {
  if (!current || (id !== undefined && current.id !== id)) return;
  current = null;
  emit();
}
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
const read = () => current;

/** The region, mounted once in the shell. Its live region is always there; the toast comes and goes inside it. */
export function Toaster() {
  const live = useSyncExternalStore(subscribe, read, () => null);
  // the one that just went stays for --d-fast (120 ms) to fade out, unless another replaced it
  const [last, setLast] = useState<ToastItem | null>(null);
  useEffect(() => {
    if (live) { setLast(live); return; }
    const t = setTimeout(() => setLast(null), 120);
    return () => clearTimeout(t);
  }, [live]);
  const item = live;
  const leaving = !live && last;
  const held = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const start = useRef<number | null>(null);

  const arm = () => {
    clearTimeout(timer.current);
    if (!item || held.current) return;
    const id = item.id;
    timer.current = setTimeout(() => dismissToast(id), item.action ? TOAST_ACTION_MS : TOAST_MS);
  };
  useEffect(() => { held.current = false; arm(); return () => clearTimeout(timer.current); }, [item]);
  const hold = () => { held.current = true; clearTimeout(timer.current); };
  const release = () => { held.current = false; arm(); };

  return (
    <div className="toast-region" role="status" aria-live="polite">
      {leaving && <div key={leaving.id} className="toast leaving" aria-hidden="true"><span className="toast-text">{leaving.text}</span></div>}
      {item && (
        <div key={item.id} className="toast" onPointerEnter={hold} onPointerLeave={release} onFocus={hold} onBlur={release}
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); dismissToast(item.id); } }}
          onPointerDown={(e) => { start.current = e.clientY; }}
          onPointerUp={(e) => { if (start.current !== null && e.clientY - start.current > 24) dismissToast(item.id); start.current = null; }}>
          <span className="toast-text">{item.text}</span>
          {item.action && (
            <button type="button" className="toast-act" onClick={() => { item.action!.run(); dismissToast(item.id); }}>{item.action.label}</button>
          )}
        </div>
      )}
    </div>
  );
}
