// Profiles v1 sections 3.3-3.4 (F2, #1912): Guided is one control, the level dial; Flexible adds the market filter
// switch. Under the dial (in the profile's own colour), three facts from BOOK_LEVELS that change with the choice; everything
// else is kaibo default, locked, behind one row (open in a right column on desktop). Switching the filter off asks first in a
// sheet; when off the row carries "Market filter off" and the start button says so. The switch is live only when the
// server's capability list says the engine reads the market filter per run (#1906); otherwise it is greyed and on.
import { useState } from "react";
import type React from "react";
import { SHIELDS } from "../lib/safetynets";
import { NAME } from "../brand/brand";
import type { Level } from "../lib/api";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { FactStrip, ListRow } from "../components/Cards";
import { Sheet } from "../components/Sheet";
import { useLayout } from "../lib/useLayout";
import { KIND_ICON } from "./Picker";
import { GROUP_ICON, NetRows } from "./NetRows";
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
      aria-valuetext={LEVELS[shown].name}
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

/** What the level allows, as three facts, and the loss it means on this pot in one sentence. */
function Facts({ level }: { level: Level }) {
  const c = consequences(level, 0);
  return <FactStrip facts={[{ label: "In stocks", value: `Up to ${c.invested}` }, { label: "One stock", value: `${c.one} at most` }, { label: "Sells all at", value: `−${c.end}` }]} />;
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
  // desktop: everything else stands open in its right column; on a phone it is a row that opens it
  const wide = useLayout() === "wide", [rest, setRest] = useState(false);
  const c = consequences(level, s.amount ?? 0), locked = SHIELDS.length - (kind === "flexible" ? 1 : 0);
  const nets = <NetRows level={level} kind={kind} yours={kind === "flexible" ? ["market_filter"] : []} />;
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
          <span className="pf-kind"><svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><path d={KIND_ICON[kind]} /></svg>{title}</span></div>
        <section className="lc pf-dialbox" aria-labelledby="pf-level-h">
          <LevelGauge level={level} onChange={setLevel} />
          <LevelDial level={level} onChange={setLevel} />
        </section>
        <div className="pf-allows">
          <div className="lc pf-facts" aria-live="polite">
            <Facts level={level} />
            {!wide && <ul className="lc-more"><ListRow icon={GROUP_ICON.nets} tone="green" title={`${locked} safety nets locked on`} sub={`Everything else is ${NAME} default`} onPress={() => setRest(true)} /></ul>}
          </div>
          <p className="pf-cap">It sells everything at {c.end} below its peak{s.amount !== null ? <>: about <span className="num">{c.loss} on ${s.amount.toLocaleString("en-US")}</span></> : ""}.</p>
        </div>
        {kind === "flexible" && (
          <section className={`lc${live ? "" : " pf-soon"}`} aria-labelledby="pf-mf-h">
            <div className="lc-row pf-switch-row">
              <span className={filterOn ? "pf-g-nets" : "pf-g-off"}><NetChip on={filterOn} /></span>
              <span className="lc-words"><b id="pf-mf-h">Market filter</b>
                <span id="pf-mf-d" className="lc-sub">{!live ? `Buys only while SPY is above its 200-day average. Switching it off arrives with the next ${NAME} release.`
                  : filterOn ? "Buys only while SPY is above its 200-day average."
                  : `Off: ${NAME} keeps buying while SPY is below its 200-day average.`}</span>
                {off && <RunBadge kind="filter" />}</span>
              <button type="button" role="switch" className="kb-tog" aria-checked={filterOn} aria-labelledby="pf-mf-h" aria-describedby="pf-mf-d"
                disabled={!live} onClick={() => { if (filterOn) setAsking(true); else setFilterOn(true); }}>
                <span aria-hidden="true" />
              </button>
            </div>
          </section>
        )}
      </div>
      {wide && <section className="pf-else" aria-labelledby="pf-else-h">
        <div className="lc"><div className="lc-row"><span className="pf-g-nets"><NetChip on /></span><span className="lc-words"><b id="pf-else-h">{locked} safety nets locked on</b><span className="lc-sub">Everything else is {NAME} default</span></span></div></div>
        {nets}
      </section>}
      <div className="pf-level-foot"><StartFooter s={s} label={label} intent={{ kind, settings }} /></div>
      {!wide && <Sheet open={rest} onClose={() => setRest(false)} title={`${locked} safety nets locked on`}><p className="pf-lead">Everything else is {NAME} default.</p>{nets}</Sheet>}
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
