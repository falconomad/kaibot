// #1943, step 3: the ranking as a grid of places: the ones it buys, the ones it keeps, the rest. "Watch one slip" moves a mark
// down the grid and says at each place what the rule does. No stock's name and no result: it only shows the rule's two lines.
import { memo, useEffect, useRef, useState, type CSSProperties } from "react";
import { HueIcon } from "../HueIcon";
import { reducedMotion } from "../../lib/a11y";

const STEP_MS = 700;
const Cells = memo(function Cells({ n, m, count }: { n: number; m: number; count: number }) {
  return <>{Array.from({ length: count }, (_, i) => <i key={i} className={i < n ? "buy" : i < m ? "keep" : "out"}>{i + 1}</i>)}</>;
});

/** The three places the mark visits, and what the rule does there. */
export function slipLines(n: number, m: number, count: number): { at: number; say: string }[] {
  const a = Math.max(1, Math.ceil(n * 0.6)), last = Math.min(count, m), b = Math.max(n, Math.round((n + last) / 2));
  const c = Math.min(count, m + Math.max(2, Math.round((count - m) / 4)));
  return [
    { at: a, say: `One stock is at rank ${a}: in the top ${n}, so it is bought.` },
    { at: b, say: `It slips to rank ${b}: still in the top ${m}, so it is kept.` },
    m >= count ? { at: count, say: `It slips to the last place, ${count}: still in the top ${m}, so it is never sold on rank.` }
      : { at: c, say: `It slips to rank ${c}: below ${m}, so it is sold.` },
  ];
}

export function RankGrid({ n, m, size }: { n: number; m: number; /** the chosen list's size; null for the S&P 500 */ size: number | null }) {
  const count = size === null ? 100 : Math.max(1, Math.min(100, size));
  const [at, setAt] = useState<number | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stop = () => { if (timer.current) clearTimeout(timer.current); };
  useEffect(() => { stop(); setAt(null); return stop; }, [n, m, count]);
  const lines = slipLines(n, m, count);
  const play = () => {
    stop();
    if (reducedMotion()) { setAt(2); return; }
    const go = (i: number) => { setAt(i); if (i < 2) timer.current = setTimeout(() => go(i + 1), STEP_MS); };
    go(0);
  };
  const place = at === null ? null : lines[at].at - 1;
  return (
    <div className="rules-rank">
      <div className="rules-rankpic" aria-hidden="true">
        <Cells n={n} m={m} count={count} />
        {place !== null && <b className="rb-slip" style={{ "--col": place % 10, "--line": Math.floor(place / 10) } as CSSProperties}>{place + 1}</b>}
      </div>
      <div className="rb-play">
        <button type="button" aria-label="Watch one stock slip down the ranking" onClick={play}><HueIcon name="play" size={20} /></button>
        <p className="rules-note" role="status">{at === null ? "It buys the bright places and keeps a stock while it stays in the tinted ones. Watch one slip."
          : reducedMotion() ? lines.map((l) => l.say).join(" ") : lines[at].say}</p>
      </div>
    </div>
  );
}
