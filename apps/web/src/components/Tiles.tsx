// The filled tiles, icon chips and small pictures of More, Settings, Help and Safety (M38 colour v6: work/m38/COLOURS.md
// 3b and 5; owner-approved 22 Dec 2026). One hue per tile, given by a tone class (tiles.css .tn-…); neighbours differ.
// Icons and pictures are decorative: the words beside them say everything. Loaded with those pages, never first.
import "./tiles.css";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

export type Tone = "blue" | "cyan" | "violet" | "mauve" | "green" | "red" | "amber" | "grey";

/** kit.py ICON paths (24 x 24, stroked). */
export const TILE_ICON = {
  sliders: "M4 7 H12 M18 7 H20 M4 17 H6 M12 17 H20 M15 4 A3 3 0 1 0 15 10 A3 3 0 1 0 15 4 M9 14 A3 3 0 1 0 9 20 A3 3 0 1 0 9 14",
  cal: "M4 6 H20 V20 H4 Z M4 10.5 H20 M8.5 3 V7 M15.5 3 V7",
  cube: "M12 3 L20 7.5 V16.5 L12 21 L4 16.5 V7.5 Z M4 7.5 L12 12 L20 7.5 M12 12 V21",
  safety: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
  warn: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01",
  pause: "M9 6 V18 M15 6 V18",
  play: "M8 5 L19 12 L8 19 Z",
  palette: "M12 3 A9 9 0 1 0 12 21 C14.5 21 13 18 14.5 16.5 C16 15 21 17 21 12 A9 9 0 0 0 12 3 M8 11 H8.01 M11 7.5 H11.01 M15.5 8.5 H15.51",
  motion: "M4 8 H14 M3 12 H11 M4 16 H14 M17 7.5 L21.5 12 L17 16.5",
  phone: "M7 3 H17 V21 H7 Z M11 18 H13",
  bell: "M6 16 V11 A6 6 0 0 1 18 11 V16 L19.5 18 H4.5 Z M10 21 H14",
  clock: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 7 V12 L15.5 14",
  people: "M9 4.5 A3.5 3.5 0 1 0 9 11.5 A3.5 3.5 0 1 0 9 4.5 M2.5 20 A6.5 6.5 0 0 1 15.5 20 M16 5 A3.5 3.5 0 0 1 16 11.3 M18 14.5 A6.5 6.5 0 0 1 21.5 20",
  key: "M8 11 A4 4 0 1 0 8 19 A4 4 0 1 0 8 11 M11 12 L19.5 3.5 M16 7 L19 10",
  user: "M12 4 A4 4 0 1 0 12 12 A4 4 0 1 0 12 4 M4.5 21 A7.5 7.5 0 0 1 19.5 21",
  gauge: "M4.5 18 A9 9 0 1 1 19.5 18 M12 14 L16 9.5 M12 13 A1.5 1.5 0 1 0 12 16 A1.5 1.5 0 1 0 12 13",
  book: "M5 4 H17 A2 2 0 0 1 19 6 V20 H7 A2 2 0 0 1 5 18 Z M5 18 A2 2 0 0 1 7 16 H19 M9 8 H15",
  refresh: "M19.5 9 A8 8 0 1 0 20 13 M20 4 V9 H15",
  trend: "M3 17 L9 11 L13 15 L21 7 M15 7 H21 V13",
  eye: "M2.5 12 C6 5.5 18 5.5 21.5 12 C18 18.5 6 18.5 2.5 12 Z M12 9.5 A2.5 2.5 0 1 0 12 14.5 A2.5 2.5 0 1 0 12 9.5",
  list: "M9 6 H20 M9 12 H20 M9 18 H20 M4.5 6 H4.51 M4.5 12 H4.51 M4.5 18 H4.51",
  out: "M14 4 H5 V20 H14 M10 12 H21 M17.5 8.5 L21 12 L17.5 15.5",
} as const;
export type TileIcon = keyof typeof TILE_ICON;

/** An icon on its tinted square: 36 px, "s" 28 px, "l" 48 px; its hue is `tone`, or the enclosing tile's. */
export function IconChip({ icon, tone, size, tick }: { icon: TileIcon; tone?: Tone; size?: "s" | "l"; tick?: boolean }) {
  const px = size === "s" ? 15 : size === "l" ? 26 : 19;
  return (
    <span className={`ti-chip${tone ? ` tn-${tone}` : ""}${size ? ` ${size}` : ""}`} aria-hidden="true">
      <svg width={px} height={px} viewBox="0 0 24 24"><path d={TILE_ICON[icon]} />{tick && <path className="ti-tick" pathLength="1" d="M8.5 12 L11 14.5 L15.5 9.5" />}</svg>
    </span>
  );
}

/** A card's title line: the chip, then the heading. */
export function CardHead({ icon, children, id, right }: { icon: TileIcon; children: ReactNode; id?: string; right?: ReactNode }) {
  return <div className="ti-head"><IconChip icon={icon} /><h2 id={id}>{children}</h2>{right}</div>;
}

const Chevron = () => <svg className="ti-chev" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6 L15 12 L9 18" /></svg>;

export interface TileProps { tone: Tone; title: ReactNode; sub?: ReactNode; lead?: ReactNode; pic?: ReactNode; className?: string }
const Inside = ({ title, sub, lead, pic }: TileProps) => <>{lead}<span className="ti-words"><b>{title}</b>{sub && <span className="ti-sub">{sub}</span>}</span>{pic}<Chevron /></>;
const cls = (p: TileProps) => `ti-tile tn-${p.tone}${p.className ? ` ${p.className}` : ""}`;

export const TileLink = ({ to, ...p }: TileProps & { to: string }) => <Link to={to} className={cls(p)}><Inside {...p} /></Link>;
/** A tile that opens a sheet. */
export const TileButton = ({ onClick, ...p }: TileProps & { onClick: () => void }) => <button type="button" className={cls(p)} aria-haspopup="dialog" onClick={onClick}><Inside {...p} /></button>;

/** The open book (Help) and the laptop with a phone (devices), kit ill(). */
export function Pic({ kind }: { kind: "book" | "devices" }) {
  return (
    <svg className="ti-pic" viewBox="0 0 96 96" aria-hidden="true">
      {kind === "book" ? <>
        <path className="c" d="M48 22C36 12 20 12 8 16v58c12-4 28-4 40 6z" /><path className="w" d="M48 22c12-10 28-10 40-6v58c-12-4-28-4-40 6z" />
        <path className="k" d="M18 32c7-1 13 0 20 3M18 46c7-1 13 0 20 3M78 32c-7-1-13 0-20 3M78 46c-7-1-13 0-20 3" />
      </> : <>
        <rect className="c" x="4" y="18" width="66" height="46" rx="8" /><rect className="d" x="11" y="25" width="52" height="32" rx="3" /><path className="b" d="M0 72h72" />
        <rect className="w" x="56" y="34" width="34" height="54" rx="9" /><rect className="d" x="61" y="41" width="24" height="37" rx="3" />
      </>}
    </svg>
  );
}

/** The pot since the start, small, from the figures already on this device; nothing is drawn with fewer than two. */
export function MiniChart({ values }: { values: number[] }) {
  const v = values.filter((n) => Number.isFinite(n));
  if (v.length < 2) return null;
  const lo = Math.min(...v), hi = Math.max(...v), x = (i: number) => (i / (v.length - 1)) * 110 + 1, y = (n: number) => 48 - ((n - lo) / (hi - lo || 1)) * 42;
  const pts = v.map((n, i) => `${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" ");
  return (
    <svg className="ti-mini" viewBox="0 0 116 54" aria-hidden="true">
      <polygon points={`1,54 ${pts} 111,54`} /><polyline points={pts} /><circle cx="111" cy={y(v[v.length - 1]).toFixed(1)} r="4" />
    </svg>
  );
}
