// The one way back (owner, 23 Dec 2026: "this back button is barely visible"): a drawn arrow in a quiet round button at the
// page's left edge, with the page's title beside it. Every page that is opened from another one uses this and nothing else.
import { type ReactNode } from "react";
import { Link } from "react-router-dom";
import "./back.css";

/** `label`: the page it goes to; it is spoken ("Back to Rules"), and shown only when no title stands beside the button.
 *  `children`: the page's title, on the same line. `phone`: phones only, where the header has no link to that page. */
export function Back({ to, onClick, label, name = `Back to ${label}`, phone = false, children }: { to?: string; onClick?: () => void; label: string; name?: string; phone?: boolean; children?: ReactNode }) {
  const p = { className: phone ? "bk bk-phone" : "bk", "aria-label": name };
  const inside = <><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5 L8 12 L15 19" /></svg>{!children && <span>{label}</span>}</>;
  const button = to ? <Link to={to} {...p}>{inside}</Link> : <button type="button" onClick={onClick} {...p}>{inside}</button>;
  return children ? <div className="bk-head">{button}{children}</div> : button;
}
