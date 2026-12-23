// The icon chips, card heads and small pictures of More, Settings and Safety. The hue comes from a tone class (tiles.css
// .tn-…).
// Icons and pictures are decorative: the words beside them say everything. Loaded with those pages, never first.
import "./tiles.css";
import { PIC, TILE_ICON, type Shape, type TileIcon } from "../lib/tileicons";
export { TILE_ICON, type TileIcon } from "../lib/tileicons";
import type { ReactNode } from "react";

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

/** A picture's shapes (lib/tileicons.ts, profiles/ill.ts): `cls` gives each role its class. */
export const shapes = (list: Shape[], cls: (s: Shape) => string) => list.map((s, i) => { const p = { className: cls(s), opacity: s.o, strokeWidth: s.s };
  return "d" in s ? <path key={i} d={s.d} {...p} /> : "r" in s ? <circle key={i} cx={s.cx} cy={s.cy} r={s.r} {...p} /> : <rect key={i} x={s.x} y={s.y} width={s.w} height={s.h} rx={s.rx} {...p} />; });

/** More's pictures. In the light theme their white parts are grey (tiles.css): white on a white card would be gone. */
export function Pic({ kind }: { kind: "bars" | "book" }) {
  return <svg className={`ti-pic tn-${kind === "bars" ? "cyan" : "violet"}`} viewBox="0 0 96 96" aria-hidden="true">{shapes(PIC[kind], (s) => (s.s ? `${s.c} l` : s.c))}</svg>;
}
