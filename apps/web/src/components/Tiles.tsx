// The filled tiles, icon chips and small pictures of More, Settings, Help and Safety (M38 colour v6: work/m38/COLOURS.md
// 3b and 5; owner-approved 22 Dec 2026). One hue per tile, given by a tone class (tiles.css .tn-…); neighbours differ.
// Icons and pictures are decorative: the words beside them say everything. Loaded with those pages, never first.
import "./tiles.css";
import { PIC, TILE_ICON, miniChart, type Shape, type TileIcon } from "../lib/tileicons";
export { TILE_ICON, type TileIcon } from "../lib/tileicons";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

export type Tone = "blue" | "cyan" | "violet" | "mauve" | "green" | "red" | "amber" | "grey";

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

/** A picture's shapes (lib/tileicons.ts, profiles/ill.ts): `cls` gives each role its class. */
export const shapes = (list: Shape[], cls: (s: Shape) => string) => list.map((s, i) => "d" in s ? <path key={i} d={s.d} className={cls(s)} strokeWidth={s.s} />
  : "r" in s ? <circle key={i} cx={s.cx} cy={s.cy} r={s.r} className={cls(s)} /> : <rect key={i} x={s.x} y={s.y} width={s.w} height={s.h} rx={s.rx} className={cls(s)} />);

/** The open book (Help) and the laptop with a phone (devices), kit ill(). */
export function Pic({ kind }: { kind: "book" | "devices" }) {
  return <svg className="ti-pic" viewBox="0 0 96 96" aria-hidden="true">{shapes(PIC[kind], (s) => (s.s ? (s.c === "k" ? "k" : "b") : s.c === "k" ? "d" : s.c))}</svg>;
}

/** The pot since the start, small, from the figures already on this device; nothing is drawn with fewer than two. */
export function MiniChart({ values }: { values: number[] }) {
  const m = miniChart(values);
  return m && <svg className="ti-mini" viewBox="0 0 116 54" aria-hidden="true"><polygon points={m.area} /><polyline points={m.line} /><circle cx={m.end.x} cy={m.end.y} r="4" /></svg>;
}
