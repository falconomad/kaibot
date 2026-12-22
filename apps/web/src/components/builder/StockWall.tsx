// #1943, step 1: some of the S&P 500's companies as tiles; a tap says the company's name and sector. Real members only
// (data/sector_lists.json, dated); which ones are shown is the shipped themes' order, no ranking. One tab stop: the arrow
// keys move along the tiles.
import { useRef, useState, type KeyboardEvent } from "react";
import { StockBadge } from "../StockBadge";
import sectorFile from "../../data/sector_lists.json";
import themesJson from "../../data/themes.json";
import { companyName } from "../../lib/companies";
import { dateWord } from "../../lib/fmt";
import type { Themes } from "../../lib/config";
import type { SectorFile } from "../../lib/sectorlists";

const FILE = sectorFile as SectorFile;
const SECTOR_OF = new Map(Object.values(FILE.sectors).flatMap((s) => s.symbols.map((x) => [x, s.label] as const)));
const WALL = [...new Set(Object.values(themesJson as Themes).flatMap((t) => t.symbols))].filter((s) => SECTOR_OF.has(s)).slice(0, 32);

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
      <p className="rules-note" role="status">{on ? <><b>{on}</b> · {companyName(on)} · {SECTOR_OF.get(on)}</> : <><b>and {SECTOR_OF.size - WALL.length} more</b>, as of {dateWord(FILE.as_of)}. Tap a tile for its name and sector.</>}</p>
    </div>
  );
}
