// Two or three pages of one segment, as an underlined pair (clean-up of 22 Dec 2026: My lists | Themes under Rules | Lists, so
// that two rows of equal pills never stand under each other). Links with their own address; the current one is aria-current.
import { Link } from "react-router-dom";
import type { Seg } from "./SegLinks";
import "./undertabs.css";

export const UnderTabs = ({ label, items, current }: { label: string; items: Seg[]; current: string }) => (
  <nav aria-label={label} className="ut">{items.map((i) => <Link key={i.key} to={i.to} replace aria-current={i.key === current ? "page" : undefined}>{i.label}</Link>)}</nav>
);
