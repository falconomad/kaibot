// Profiles v1 sections 3.3-3.4 (F2, #1912): Guided is one control, the level dial; Flexible adds the market filter
// switch. Under the dial, three consequence lines from BOOK_LEVELS that change with the choice; everything else is
// kaibo default, locked, in a fold (open in a right column on desktop). Switching the filter off asks first in a
// sheet; when off the row carries "Market filter off" and the start button says so. The switch is live only when the
// server's capability list says the engine reads the market filter per run (#1906); otherwise it is greyed and on.
import { useEffect, useRef, useState } from "react";
import type React from "react";
import { SHIELDS } from "../lib/safetynets";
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

const CX = 159, CY = 142, R = 112;
const angleOf = (p: number) => Math.PI * (1 - (0.1 + p * 0.4));
const pt = (a: number) => [CX + R * Math.cos(a), CY - R * Math.sin(a)] as const;
const LV_VAR: Record<Level, string> = { conservative: "var(--lv-steady)", balanced: "var(--lv-balanced)", aggressive: "var(--lv-hunter)" };

/** The level gauge (prototype Guided, COLOURS.md 6): an arc with three stops; the knob follows the finger and snaps to
 *  the nearest level on release; arrow keys move it. The big figure is the share of the pot in stocks. */
export function LevelGauge({ level, onChange }: { level: Level; onChange: (l: Level) => void }) {
  const idx = LEVEL_ORDER.indexOf(level);
  const [drag, setDrag] = useState<number | null>(null);
  const p = drag ?? idx;
  const shown = LEVEL_ORDER[Math.round(p)];
  const a0 = angleOf(0), a = angleOf(p);
  const [x0, y0] = pt(a0), [kx, ky] = pt(a);
  const fromEvent = (e: React.PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect(), s = 318 / (r.width || 318);
    const ang = Math.atan2(CY - (e.clientY - r.top) * s, (e.clientX - r.left) * s - CX);
    return Math.max(0, Math.min(2, (1 - (ang < -Math.PI / 2 ? Math.PI : Math.max(0, ang)) / Math.PI - 0.1) / 0.4));
  };
  const end = () => { if (drag !== null) { onChange(LEVEL_ORDER[Math.round(drag)]); setDrag(null); } };
  return (
    <div className="pf-gauge" role="slider" tabIndex={0} aria-label="How bold" aria-valuemin={0} aria-valuemax={2} aria-valuenow={Math.round(p)}
      aria-valuetext={LEVELS[shown].name} style={{ "--lv": LV_VAR[shown] } as React.CSSProperties}
      onPointerDown={(e) => { try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* no capture in this browser */ } setDrag(fromEvent(e)); }}
      onPointerMove={(e) => { if (drag !== null) setDrag(fromEvent(e)); }} onPointerUp={end} onPointerCancel={end}
      onKeyDown={(e) => {
        const d = e.key === "ArrowRight" || e.key === "ArrowUp" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowDown" ? -1 : 0;
        if (d) { e.preventDefault(); onChange(LEVEL_ORDER[Math.max(0, Math.min(2, idx + d))]); }
      }}>
      <svg viewBox="0 0 318 158" aria-hidden="true">
        <path d={`M${pt(angleOf(0)).join(",")}A${R},${R} 0 0 1 ${pt(angleOf(2)).join(",")}`} className="pf-gauge-track" />
        <path d={`M${x0},${y0}A${R},${R} 0 0 1 ${kx},${ky}`} className="pf-gauge-arc" />
        {[0, 1, 2].map((i) => { const [x, y] = pt(angleOf(i)); return <circle key={i} cx={x} cy={y} r="4" className="pf-gauge-dot" />; })}
        <circle cx={kx} cy={ky} r="24" className="pf-gauge-halo" /><circle cx={kx} cy={ky} r="15" className="pf-gauge-knob" />
      </svg>
      <span className="pf-gauge-fig num">{BOOK_LEVELS[shown].capPct}%</span>
      <span className="pf-gauge-cap">of the pot in stocks</span>
    </div>
  );
}

export function Consequences({ level, pot }: { level: Level; pot: number | null }) {
  const c = consequences(level, pot ?? 0);
  // the key re-mounts a figure when it changes, so it rises 4 px and fades in (no counting up)
  const fig = (v: string) => <b key={`${level}-${v}`} className={`pf-fig pf-lv-${level} num`}>{v}</b>;
  return (
    <div className="pf-cons" aria-live="polite">
      <span>Up to {fig(c.invested)} of the pot in stocks</span>
      <span>No stock above {fig(c.one)}</span>
      <span>Sells everything at {fig(c.end)} below peak{pot !== null && <> <span className="pf-muted">(about {c.loss} on ${pot.toLocaleString("en-US")})</span></>}</span>
    </div>
  );
}

/** A net's state chip (COLOURS.md 5): green shield with a tick when on, amber shield struck through when off. */
export function NetChip({ on }: { on: boolean }) {
  return (
    <span className={`pf-chip pf-netchip ${on ? "pf-g-nets" : "pf-g-off"}`} aria-hidden="true">
      <svg width="19" height="19" viewBox="0 0 24 24"><path d="M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z" />
        <path d={on ? "M8.5 12 L11 14.5 L15.5 9.5" : "M4 4 L20 20"} /></svg>
    </span>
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
        <div className="pf-hdr"><h1 className="pf-h1" id="pf-level-h">How bold?</h1>
          <span className="pf-tag yours pf-name-tag"><Chip d={KIND_ICON[kind]} small />{title}</span></div>
        <section className="pf-box pf-dialbox" aria-labelledby="pf-level-h">
          <LevelGauge level={level} onChange={setLevel} />
          <LevelDial level={level} onChange={setLevel} />
          <Consequences level={level} pot={s.amount} />
        </section>
        {kind === "flexible" && (
          <section className={`pf-box pf-gcard ${filterOn ? "pf-g-nets" : "pf-g-off"}${live ? "" : " pf-soon"}`} aria-labelledby="pf-mf-h">
            <div className="pf-switch-row">
              <NetChip on={filterOn} />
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
        <summary className="pf-g-nets"><NetChip on />Everything else is {NAME} default ({SHIELDS.length - (kind === "flexible" ? 1 : 0)} safety nets locked on)</summary>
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
