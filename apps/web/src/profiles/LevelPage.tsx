// Profiles v1 sections 3.3-3.4 (F2, #1912): Guided is one control, the level dial; Flexible adds the market filter
// switch. Under the dial, three consequence lines from BOOK_LEVELS that change with the choice; everything else is
// kaibo default, locked, in a fold (open in a right column on desktop). Switching the filter off asks first in a
// sheet; when off the row carries "Market filter off" and the start button says so. The switch is live only when the
// server's capability list says the engine reads the market filter per run (#1906); otherwise it is greyed and on.
import { useEffect, useRef, useState } from "react";
import { NAME } from "../brand/brand";
import type { Level } from "../lib/api";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { Sheet } from "../components/Sheet";
import { Chip, KIND_ICON } from "./Picker";
import { NetRows } from "./NetRows";
import { RunBadge } from "./Badge";
import { StartFooter } from "./StartFooter";
import type { ProfileStart } from "./useStart";
import type { Capabilities, Settings } from "./types";
import "../components/toggle.css";

export const LEVEL_ORDER: Level[] = ["conservative", "balanced", "aggressive"];
const usd = (n: number) => `−$${Math.round(n).toLocaleString("en-US")}`;

/** Whether the engine reads the market filter per run now (kb_profile_capabilities, field `market_filter`). */
export const filterLive = (caps: Capabilities | null | undefined) => caps?.fields.some((f) => f.key === "market_filter" && f.live === true) === true;

/** The three consequence lines of a level, on this pot. */
export function consequences(level: Level, pot: number) {
  const b = BOOK_LEVELS[level];
  return { invested: `${b.capPct}%`, one: `${b.namePct}%`, end: `${b.endPct}%`, loss: usd((pot * b.endPct) / 100) };
}

/** The level dial: a three-step segmented radiogroup (Steady · Balanced · Hunter) with arrow keys. */
export function LevelDial({ level, onChange }: { level: Level; onChange: (l: Level) => void }) {
  const move = (step: number) => {
    const to = LEVEL_ORDER[(LEVEL_ORDER.indexOf(level) + step + 3) % 3];
    onChange(to);
    document.getElementById(`pf-lv-${to}`)?.focus();
  };
  return (
    <div className="seg pf-dial" role="radiogroup" aria-label="How bold">
      {LEVEL_ORDER.map((l) => (
        <button key={l} id={`pf-lv-${l}`} type="button" role="radio" aria-checked={l === level} tabIndex={l === level ? 0 : -1}
          onClick={() => onChange(l)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); move(1); }
            else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); move(-1); }
          }}>{LEVELS[l].name}</button>
      ))}
    </div>
  );
}

export function Consequences({ level, pot }: { level: Level; pot: number }) {
  const c = consequences(level, pot);
  // the key re-mounts a figure when it changes, so it rises 4 px and fades in (no counting up)
  const fig = (v: string) => <b key={`${level}-${v}`} className={`pf-fig pf-lv-${level} num`}>{v}</b>;
  return (
    <div className="pf-cons" aria-live="polite">
      <span>Up to {fig(c.invested)} of the pot in stocks</span>
      <span>No stock above {fig(c.one)}</span>
      <span>Sells everything at {fig(c.end)} below peak <span className="pf-muted">(about {c.loss} on ${pot.toLocaleString("en-US")})</span></span>
    </div>
  );
}

export function LevelPage({ kind, s, back }: { kind: "guided" | "flexible"; s: ProfileStart; back: () => void }) {
  const title = kind === "guided" ? "Guided" : "Flexible";
  const [level, setLevel] = useState<Level>("balanced");
  const [filterOn, setFilterOn] = useState(true);
  const [asking, setAsking] = useState(false);
  // desktop: the "everything else" fold starts open in its right column; the phone starts it closed
  const fold = useRef<HTMLDetailsElement>(null);
  useEffect(() => { if (fold.current && window.matchMedia?.("(min-width: 761px)").matches) fold.current.open = true; }, []);
  const live = filterLive(s.caps.data);
  const off = kind === "flexible" && !filterOn;
  // only the keys this kind exposes; the filter is sent only when it is off (absent = kaibo default, on)
  const settings: Settings = kind === "flexible" && off ? { level, market_filter: false } : { level };
  const label = `Start with ${title} · ${LEVELS[level].name}${off ? " · filter off" : ""}`;
  return (
    <div className={`pf-level pf-k-${kind}`}>
      <div className="pf-level-main">
        <button type="button" className="linkbtn pf-back" onClick={back}>‹ Profiles</button>
        <span className="pf-tag yours pf-name-tag"><Chip d={KIND_ICON[kind]} small />{title}</span>
        <h1 className="pf-h1" id="pf-level-h">How bold?</h1>
        <section className="pf-box" aria-labelledby="pf-level-h">
          <LevelDial level={level} onChange={setLevel} />
          <Consequences level={level} pot={s.amount} />
        </section>
        {kind === "flexible" && (
          <section className={live ? "pf-box" : "pf-box pf-soon"} aria-labelledby="pf-mf-h">
            <div className="pf-switch-row">
              <span className="pf-switch-text"><b id="pf-mf-h">Market filter</b>
                <span id="pf-mf-d" className="pf-muted">{!live ? `Buys only while SPY is above its 200-day average. Switching it off arrives with the next ${NAME} release.`
                  : filterOn ? "Buys only while SPY is above its 200-day average."
                  : `Off: ${NAME} keeps buying while SPY is below its 200-day average.`}</span></span>
              <button type="button" role="switch" className="kb-tog" aria-checked={filterOn} aria-labelledby="pf-mf-h" aria-describedby="pf-mf-d"
                disabled={!live} onClick={() => { if (filterOn) setAsking(true); else setFilterOn(true); }}>
                <span aria-hidden="true" />
              </button>
            </div>
            {off && <RunBadge kind="filter" />}
          </section>
        )}
      </div>
      <details className="pf-else" ref={fold}>
        <summary>Everything else is {NAME} default ({kind === "flexible" ? 11 : 12} safety nets locked on)</summary>
        <NetRows level={level} kind={kind} yours={kind === "flexible" ? ["market_filter"] : []} />
      </details>
      <div className="pf-level-foot"><StartFooter s={s} label={label} intent={{ kind, settings }} /></div>
      <Sheet open={asking} onClose={() => setAsking(false)} title="Switch off the market filter?">
        <p>Without it, {NAME} keeps buying while SPY is below its 200-day average, as in the falls of 2008 and 2022. The run end at{" "}
          {BOOK_LEVELS[level].endPct}% below peak still applies.</p>
        <div className="pf-sheet-actions">
          {/* the safe choice first, and it takes the focus (Sheet focuses the first control) */}
          <button type="button" className="primary" onClick={() => setAsking(false)}>Keep the filter on</button>
          <button type="button" onClick={() => { setFilterOn(false); setAsking(false); }}>Switch it off</button>
        </div>
      </Sheet>
    </div>
  );
}
