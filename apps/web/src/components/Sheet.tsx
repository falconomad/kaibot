// v4 bottom sheet (docs/design/mobile_first_v4.md, "Bottom sheet"): detail behind a tap. A modal dialog that slides up
// from the bottom on phones and sits centred near the bottom on wider screens.
// - Opens on a spring (--ease-spring, transform only); closes in 240 ms; with reduced motion it appears and goes in place.
// - Closes on the X, Escape, a tap on the scrim, and a downward drag (#1662, audit 7 D7-3), like a native sheet:
//   the sheet follows the finger from the grabber and title bar, or from the body when the body is scrolled to its top;
//   the scrim fades with the drag; on release it closes when it was pulled past a quarter of its height OR flicked
//   down faster than 0.5 px/ms, and otherwise springs back. A drag that closes ends the slide from where the finger
//   left it. A drag only ever closes (the same as "Keep running" / the X): it never confirms anything.
// - Focus moves into the sheet and returns to the element that opened it; Tab stays inside while it is open; the page
//   behind (#root) is inert while it is open.
// - `nav` (S7-20, #1656): previous and next arrows in the title bar, to go through a list without closing the sheet.
// - Height never animates; long content scrolls inside the sheet.
// - `hold` (owner, 26 Dec 2026): for a sheet whose answers come after it opens. It is as tall as it can be ("tall") or two thirds
//   ("half") from the start, so an answer never pushes its top up or lets it drop (components/stocksummary.css).
// - `side` (#1333 g): from 1,100 px (#1371: one breakpoint set) a full-height panel at the right edge with no grabber and a light scrim, so the
//   page beside it (the Positions table) stays in view. Phones and tablets keep the sheet. The side panel is not dragged.
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { reducedMotion } from "../lib/a11y";
import { keyboardViewport } from "../lib/viewport";

const CLOSE_MS = 240;
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
/** Release rule (#1662): close past this share of the sheet's height, or above this downward speed (px/ms). */
export const CLOSE_SHARE = 0.25;
export const CLOSE_SPEED = 0.5;
/** Movement (px) before a touch on the body counts as a drag and not a tap or a scroll. */
const SLOP = 8;
/** Where nothing starts a drag: fields and controls that take a drag of their own. */
const NO_DRAG = "input, textarea, select, [role=slider], [data-no-drag]";

/** What a release does: "close" past CLOSE_SHARE of the height or on a downward flick faster than CLOSE_SPEED,
 *  otherwise "back". A flick needs a little travel (12 px), so a tap with a twitch never closes. */
export function sheetRelease({ dy, v, h }: { dy: number; v: number; h: number }): "close" | "back" {
  if (dy <= 0) return "back";
  if (h > 0 && dy > h * CLOSE_SHARE) return "close";
  return v > CLOSE_SPEED && dy > 12 ? "close" : "back";
}

/** Sheets open at once share one inert page: the last to close lets it go. */
let openSheets = 0;
const pageRoot = () => (typeof document === "undefined" ? null : document.getElementById("root"));

/** The page behind does not scroll while a sheet is on the screen, and it does not move either (owner, 31 Dec 2026): where the
 *  browser's scrollbar takes room (a Mac with a mouse, Windows), hiding it makes the page wider, so that room is kept as padding.
 *  Measured, not assumed: 0 on phones. Sheets open at once share one lock, and the last to leave lifts it. */
let locks = 0;
let before = { overflow: "", paddingRight: "" };
export function lockScroll(): () => void {
  const { style } = document.body;
  if (!locks++) {
    before = { overflow: style.overflow, paddingRight: style.paddingRight };
    const page = document.documentElement, w = page.clientWidth;
    style.overflow = "hidden";
    const bar = page.clientWidth - w;
    if (bar > 0) style.paddingRight = `${bar}px`;
  }
  return () => { if (!--locks) Object.assign(style, before); };
}

interface Drag { y0: number; dy: number; y: number; t: number; v: number; h: number; on: boolean }

export interface SheetNav { prev?: (() => void) | null; next?: (() => void) | null; prevLabel?: string; nextLabel?: string }

export function Sheet({ open, onClose, title, children, side = false, nav, hold }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; side?: boolean; nav?: SheetNav; hold?: "tall" | "half" }) {
  const [shown, setShown] = useState(open);   // mounted
  const [leaving, setLeaving] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const scrim = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const drag = useRef<Drag | null>(null);
  const openedAt = useRef(0);
  const openRef = useRef(open);
  openRef.current = open;
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const id = useId();
  const inertHeld = useRef(false);
  const holdPage = () => { if (inertHeld.current) return; inertHeld.current = true; openSheets += 1; pageRoot()?.setAttribute("inert", ""); };
  // let the page go before focus goes back to the opener on it (an inert element cannot take focus)
  const releasePage = () => { if (!inertHeld.current) return; inertHeld.current = false; openSheets = Math.max(0, openSheets - 1); if (!openSheets) pageRoot()?.removeAttribute("inert"); };

  useEffect(() => {
    if (open) { opener.current = document.activeElement; setShown(true); setLeaving(false); return; }
    if (!shown) return;
    releasePage();
    setLeaving(true);
    const t = setTimeout(() => { setShown(false); setLeaving(false); (opener.current as HTMLElement | null)?.focus?.(); }, reducedMotion() ? 0 : CLOSE_MS);
    return () => clearTimeout(t);
  }, [open]);

  useEffect(() => {
    if (!shown || leaving) return;
    openedAt.current = performance.now();
    const el = panel.current;
    (el?.querySelector<HTMLElement>("[data-autofocus]") ?? el)?.focus();
    holdPage();
    return releasePage;
  }, [shown, leaving]);
  // until the sheet is gone, not only until it starts to leave: a scrollbar that comes back earlier pushes the leaving sheet aside
  useLayoutEffect(() => (shown ? lockScroll() : undefined), [shown]);

  // A drag from the body (touch only): the body scrolls as usual; only a downward pull while it is at its top moves the
  // sheet. Native listeners, because React's touchmove is passive and cannot stop the page from scrolling.
  useEffect(() => {
    const b = body.current;
    if (!shown || leaving || !b) return;
    let start: { x: number; y: number; ok: boolean } | null = null;
    const ts = (e: TouchEvent) => {
      const t = e.touches[0];
      start = e.touches.length === 1 && draggable() && !(e.target as Element).closest?.(NO_DRAG) ? { x: t.clientX, y: t.clientY, ok: b.scrollTop <= 0 } : null;
    };
    const tm = (e: TouchEvent) => {
      const t = e.touches[0];
      if (!start || !t) return;
      if (!drag.current?.on) {
        const dx = t.clientX - start.x, dy = t.clientY - start.y;
        if (Math.abs(dy) < SLOP && Math.abs(dx) < SLOP) return;
        if (!start.ok || b.scrollTop > 0 || dy <= 0 || Math.abs(dx) > Math.abs(dy)) { start = null; return; }
        begin(start.y);
      }
      e.preventDefault();
      follow(t.clientY);
    };
    const te = () => { if (start && drag.current?.on) release(); start = null; };
    b.addEventListener("touchstart", ts, { passive: true });
    b.addEventListener("touchmove", tm, { passive: false });
    b.addEventListener("touchend", te);
    b.addEventListener("touchcancel", te);
    return () => { b.removeEventListener("touchstart", ts); b.removeEventListener("touchmove", tm); b.removeEventListener("touchend", te); b.removeEventListener("touchcancel", te); };
  }, [shown, leaving]); // eslint-disable-line react-hooks/exhaustive-deps
  // 30 Dec 2026: a text with nothing to focus in it takes the focus itself, so that the keyboard can scroll it (axe
  // scrollable-region-focusable). Followed, as an answer can come after the sheet opens.
  useEffect(() => {
    const b = body.current;
    if (!shown || !b) return;
    const look = () => { if (!b.querySelector(FOCUSABLE)) b.tabIndex = 0; else if (document.activeElement !== b) b.removeAttribute("tabindex"); };
    look();
    const m = new MutationObserver(look);
    m.observe(b, { childList: true, subtree: true });
    return () => m.disconnect();
  }, [shown]);
  // D7-15: while open, the sheet sits in the visible part of the screen, above an iPhone's keyboard (lib/viewport.ts).
  useEffect(() => (shown && root.current ? keyboardViewport(root.current) : undefined), [shown]);

  // Keys are handled on the sheet itself (React events bubble through the portal to whatever opened it, and an
  // opener that stops propagation would otherwise hide them from a document listener).
  const onKey = (e: React.KeyboardEvent) => {
    const el = panel.current;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onClose(); return; }
    if (e.key !== "Tab" || !el) return;
    const f = [...el.querySelectorAll<HTMLElement>(FOCUSABLE)];
    if (!f.length) { e.preventDefault(); return; }
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && (document.activeElement === first || document.activeElement === el)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };

  /** The side panel (wide screens) is not dragged. */
  function draggable() {
    return !(side && typeof window !== "undefined" && window.matchMedia?.("(min-width: 1100px)").matches);
  }
  function begin(y: number) {
    const p = panel.current;
    if (!p) return;
    drag.current = { y0: y, dy: 0, y, t: performance.now(), v: 0, h: p.getBoundingClientRect().height || p.offsetHeight, on: true };
    p.style.transition = "none";
    if (scrim.current) scrim.current.style.transition = "none";
    // data-moved: the open animation stops for good (taking it off and back would replay it); app.css
    root.current?.setAttribute("data-moved", "");
    root.current?.setAttribute("data-dragging", "");
  }
  function follow(y: number) {
    const d = drag.current, p = panel.current;
    if (!d || !p) return;
    const now = performance.now(), dt = now - d.t;
    // speed in px/ms, smoothed so one late event does not decide a flick
    if (dt > 0) d.v = 0.8 * ((y - d.y) / dt) + 0.2 * d.v;
    d.y = y; d.t = now;
    const raw = y - d.y0;
    // pulled up past where it rests: a little give (a third), never more than 24 px (the strip under it covers that)
    d.dy = raw >= 0 ? raw : -Math.min(24, -raw / 3);
    p.style.transform = `translateY(${d.dy}px)`;
    if (scrim.current) scrim.current.style.opacity = String(d.h > 0 ? Math.max(0, Math.min(1, 1 - d.dy / d.h)) : 1);
  }
  function release() {
    const d = drag.current, p = panel.current;
    drag.current = null;
    root.current?.removeAttribute("data-dragging");
    if (!d || !p) return;
    // a pause before lifting the finger is not a flick
    const v = performance.now() - d.t > 100 ? 0 : d.v;
    const still = reducedMotion();
    if (sheetRelease({ dy: d.dy, v, h: d.h }) === "close") {
      // finish the slide from here: the rest of the height at the flick's speed, between 120 and 240 ms
      const rest = Math.max(0, d.h - d.dy);
      const ms = still ? 0 : Math.round(Math.max(120, Math.min(CLOSE_MS, rest / Math.max(v, rest / CLOSE_MS))));
      root.current?.setAttribute("data-drag", "out");
      p.style.transition = ms ? `transform ${ms}ms var(--ease-out)` : "none";
      p.style.transform = "translateY(100%)";
      if (scrim.current) { scrim.current.style.transition = ms ? `opacity ${ms}ms var(--ease-out)` : "none"; scrim.current.style.opacity = "0"; }
      closeRef.current();
      // a sheet its opener kept open (it ignored onClose) comes back
      setTimeout(() => { if (openRef.current && panel.current) { root.current?.removeAttribute("data-drag"); springBack(panel.current); } }, CLOSE_MS + 60);
      return;
    }
    springBack(p);
  }
  function springBack(p: HTMLElement) {
    const still = reducedMotion();
    p.style.transition = still ? "none" : "transform var(--d-sheet) var(--ease-spring)";
    p.style.transform = "";
    if (scrim.current) { scrim.current.style.transition = still ? "none" : "opacity var(--d-sheet) var(--ease)"; scrim.current.style.opacity = ""; }
  }

  if (!shown || typeof document === "undefined") return null;
  const down = (e: React.PointerEvent) => {
    if (!draggable() || (e.pointerType === "mouse" && e.button !== 0) || (e.target as Element).closest?.("button")) return;
    begin(e.clientY);
    try { (e.currentTarget as Element).setPointerCapture?.(e.pointerId); } catch { /* a pointer the browser no longer tracks */ }
  };
  const move = (e: React.PointerEvent) => { if (drag.current?.on) follow(e.clientY); };
  const up = () => { if (drag.current?.on) release(); };
  return createPortal(
    <div ref={root} className={`sheet-root ${side ? "side" : ""} ${hold ? `hold-${hold}` : ""} ${leaving ? "leaving" : ""}`} onKeyDown={onKey}>
      <div ref={scrim} className="sheet-scrim" onClick={onClose} aria-hidden="true" />
      <div ref={panel} className="sheet" role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1}>
        <div className="sheet-head" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
          <span className="sheet-grab" aria-hidden="true" />
          <h2 id={id} className="sheet-title">{title}</h2>
          {nav && (nav.prev || nav.next) && (
            <span className="sheet-nav">
              <button type="button" className="sheet-step" aria-label={nav.prevLabel ?? "Previous"} disabled={!nav.prev} onClick={() => nav.prev?.()}>
                <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M15 6 L9 12 L15 18" /></svg>
              </button>
              <button type="button" className="sheet-step" aria-label={nav.nextLabel ?? "Next"} disabled={!nav.next} onClick={() => nav.next?.()}>
                <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M9 6 L15 12 L9 18" /></svg>
              </button>
            </span>
          )}
          <button type="button" className="sheet-x" aria-label="Close" onClick={onClose}>
            <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"><path d="M6 6 L18 18 M18 6 L6 18" /></svg>
          </button>
        </div>
        {/* the second tap of a double tap, on the button that opened the sheet, must not land on its own button ("Sell");
            a key press or a screen reader has no pointer detail and is never held back. A sheet on its way out takes no press at all:
            its command was answered, and the same button would send a second one (R21-APP-3) */}
        <div ref={body} className="sheet-body" onClickCapture={(e) => { if (!open || (e.detail > 0 && performance.now() - openedAt.current < 400)) { e.stopPropagation(); e.preventDefault(); } }}>{children}</div>
      </div>
    </div>,
    document.body,
  );
}
