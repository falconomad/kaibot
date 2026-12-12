// The header's menu button (docs/design/page_map_v5.md sections 3, 4 and 10): "More ▾" on tablets and the account menu.
// A button with aria-expanded and aria-haspopup="menu" that opens a small popover of links (the design system's
// "menu": the sheet's surface, corner 16, hairline, --elev-sheet). Focus moves to the first item; arrow keys, Home and
// End move; Escape closes and returns focus to the button; Tab, a click outside or choosing an item closes it.
// No link inside a button and no button inside a link.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

export interface MenuItem {
  /** A link (to) or an action (onSelect, e.g. Sign out). */
  to?: string; onSelect?: () => void;
  label: string;
  /** The Safety (Engine) dot, repeated on the item. */
  dot?: "breach" | "offline" | null;
  /** Screen-reader name when the dot carries meaning ("Safety, halted"). */
  ariaLabel?: string;
  warm?: { onPointerEnter: () => void; onFocus: () => void };
}

export function NavMenu({ label, items, className = "", dot, buttonLabel, icon, active }: {
  label: ReactNode; items: MenuItem[]; className?: string; dot?: "breach" | "offline" | null;
  /** The button's accessible name when its text is an icon or needs more words. */
  buttonLabel?: string; icon?: ReactNode; active?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const id = useId();
  const { pathname } = useLocation();
  // a navigation closes it
  useEffect(() => { setOpen(false); }, [pathname]);
  useEffect(() => {
    if (!open) return;
    const first = pop.current?.querySelector<HTMLElement>('[role="menuitem"]');
    first?.focus();
    const away = (e: Event) => {
      const t = e.target as Node | null;
      if (t && (pop.current?.contains(t) || btn.current?.contains(t))) return;
      setOpen(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);
  const onKey = (e: React.KeyboardEvent) => {
    const all = [...(pop.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
    const i = all.indexOf(document.activeElement as HTMLElement);
    const go = (n: number) => { e.preventDefault(); all[(n + all.length) % all.length]?.focus(); };
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); btn.current?.focus(); }
    else if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(all.length - 1);
    else if (e.key === "Tab") setOpen(false);
  };
  return (
    <div className={`navmenu ${className}`} onKeyDown={open ? onKey : undefined}>
      <button ref={btn} type="button" className={`navmenu-btn${active ? " active" : ""}`} aria-haspopup="menu" aria-expanded={open}
        aria-controls={open ? id : undefined} aria-label={buttonLabel}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => { if (!open && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); setOpen(true); } }}>
        {icon}{label}
        {dot && <i className={`tab-dot nav-dot ${dot}`} aria-hidden="true" />}
      </button>
      {open && (
        <div ref={pop} id={id} role="menu" className="navmenu-pop" aria-label={buttonLabel ?? (typeof label === "string" ? label : undefined)}>
          {items.map((it) => it.to ? (
            <NavLink key={it.label} to={it.to} role="menuitem" tabIndex={-1} end={it.to === "/"} aria-label={it.ariaLabel}
              {...it.warm} onClick={() => setOpen(false)}>
              {it.label}{it.dot && <i className={`tab-dot nav-dot ${it.dot}`} aria-hidden="true" />}
            </NavLink>
          ) : (
            <button key={it.label} type="button" role="menuitem" tabIndex={-1} onClick={() => { setOpen(false); it.onSelect?.(); }}>{it.label}</button>
          ))}
        </div>
      )}
    </div>
  );
}
