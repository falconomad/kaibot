// #1943, step 1: some of the S&P 500's companies as tiles; a tap says the company's name and sector. Real members only
// (data/sector_lists.json, dated); which ones are shown is the shipped themes' order, no ranking. One tab stop: the arrow
// keys move along the tiles.
import { useRef, useState, type KeyboardEvent } from "react";
import { StockBadge } from "../StockBadge";
import { SECTOR_OF, WALL, WALL_AS_OF } from "../../lib/builderPics";
import { companyName } from "../../lib/companies";
import { dateWord } from "../../lib/fmt";

export function StockWall() {
  const [on, setOn] = useState<string | null>(null);
  const [at, setAt] = useState(0);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const key = (e: KeyboardEvent, i: number) => {
    const to = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? WALL.length - 1 : null;
    if (to === null || to < 0 || to >= WALL.length) return;
    e.preventDefault(); setAt(to); refs.current[to]?.focus();
  };
  return (
    <div className="rb-wallbox">
      <div className="rb-wall" role="group" aria-label="Some of its companies">
        {WALL.map((s, i) => (
          <button key={s} type="button" ref={(el) => { refs.current[i] = el; }} tabIndex={i === at ? 0 : -1} aria-label={s} aria-pressed={on === s} style={{ animationDelay: `${Math.min(i * 16, 160)}ms` }}
            onKeyDown={(e) => key(e, i)} onClick={() => { setAt(i); setOn(s); }}><StockBadge symbol={s} size={36} whole /></button>
        ))}
      </div>
      <p className="rules-note" role="status">{on ? <><b>{on}</b> · {companyName(on)} · {SECTOR_OF.get(on)}</> : <><b>and {SECTOR_OF.size - WALL.length} more</b>, as of {dateWord(WALL_AS_OF)}. Tap a tile for its name and sector.</>}</p>
    </div>
  );
}
