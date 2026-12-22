// #1943: a theme or a sector, opened from Rules › Lists › Themes (lazy): all its stocks with their tickers, "Add to my
// pick", and the next or previous one by the arrows in the title bar or a sideways swipe. Nothing is saved here.
import { useRef, useState } from "react";
import { HueIcon } from "./HueIcon";
import { Sheet } from "./Sheet";
import { StockBadge } from "./StockBadge";
import { groupLook } from "../lib/hues";
import { LIST_MIN } from "../lib/rules";
import { sectorMeta, type ReadySector } from "../lib/sectorlists";
import "./themepreview.css";

/** A swipe that moves on: at least 44 px sideways, and more sideways than up or down. */
export const swipeStep = (dx: number, dy: number): -1 | 0 | 1 => (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 1 : -1) : 0);

export default function ThemePreview({ groups, at, move, picked, toggle, onClose }: { groups: ReadySector[]; at: number | null; move: (to: number) => void;
  picked: string[]; toggle: (key: string) => void; onClose: () => void }) {
  const [dir, setDir] = useState<1 | -1>(1);
  const last = useRef(at ?? 0);
  if (at !== null) last.current = at; // the closing sheet keeps showing its last group
  const i = last.current, g = groups[i];
  const from = useRef<{ x: number; y: number } | null>(null);
  const go = (d: 1 | -1) => { setDir(d); move((i + d + groups.length) % groups.length); };
  if (!g) return null;
  const on = picked.includes(g.key), { hue, icon } = groupLook(g.key, g.symbols);
  return (
    <Sheet open={at !== null} onClose={onClose} title={g.label} nav={{ prev: () => go(-1), next: () => go(1), prevLabel: "Previous theme", nextLabel: "Next theme" }}>
      <div className={`tp ${hue}`} onPointerDown={(e) => { from.current = { x: e.clientX, y: e.clientY }; }} onPointerCancel={() => { from.current = null; }}
        onPointerUp={(e) => { const s = from.current; from.current = null; const d = s ? swipeStep(e.clientX - s.x, e.clientY - s.y) : 0; if (d) go(d); }}>
        <div key={g.key} className={`tp-page ${dir > 0 ? "fwd" : "back"}`}>
          <p className="tp-head" role="status"><span className="tp-icon"><HueIcon name={icon} size={24} /></span>
            <span><b>{sectorMeta(g, LIST_MIN)}</b><span className="muted tp-pos">{i + 1} of {groups.length} · swipe, or use the arrows</span><span className="sr-only">{g.label}</span></span></p>
          <ul className="tp-tiles" aria-label={`Stocks in ${g.label}`}>
            {g.symbols.map((s, n) => <li key={s} style={{ animationDelay: `${Math.min(n * 16, 200)}ms` }}><StockBadge symbol={s} size={44} whole /><span className="num">{s}</span></li>)}
          </ul>
        </div>
        <button type="button" className={g.fits && !on ? "primary" : undefined} disabled={!g.fits} onClick={() => toggle(g.key)}>{on ? "Take it out of my pick" : "Add to my pick"}</button>
        <button type="button" onClick={onClose}>Done</button>
      </div>
    </Sheet>
  );
}
