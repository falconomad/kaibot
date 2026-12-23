// The Custom profile's controls (#1913, profiles_v1.md 3.6 and 6): one row per setting, drawn from the server's
// capability list. Switches for nets and on/off limits, sliders with a number twin for values, segmented controls for
// choices, choice cards for the rule. A setting the engine does not read yet (`live: false`) is greyed and inert with
// "arrives with the next kaibo release"; it is never hidden and never active.
import { useId, type ReactNode } from "react";
import { Go } from "../../components/Signs";
import { RadioGroup } from "../../components/ConfigControls";
import { Slider, Toggle } from "./inputs";
import { Chip } from "../Picker";
import { count, fromSettings, stocksWord } from "./universe";
import type { AlwaysOn, Capabilities, Json, Level, ProfileField, Settings } from "./contract";
import {
  type Group, WORDS, fieldMap, is, groupCount, hasSwitch, isOff, label, levelOf, onValue, optionLabel, risk, sentence, show,
  universeWords,
} from "./model";
import { NAME } from "../../brand/brand";
import { rowOf } from "../../lib/safetynets";

export const SOON = `arrives with the next ${NAME} release`;

export interface RowCtx {
  caps: Capabilities;
  eff: Settings;                 // the draft, every key filled
  base: Settings | null;         // the saved values ("was X"); null in the wizard (everything starts at Kaibo default)
  busy: boolean;                 // saving: readable, not editable
  errors: Record<string, string>;
  set: (key: string, v: Json) => void;
  invalid: (key: string, bad: boolean) => void;
  openUniverse?: () => void;
}

const SHIELD = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z";
/** A safety net's state (COLOURS.md 5): green shield with a tick when on, amber shield struck through when off. The words
 *  beside it (the switch's state, the count) say it too; the chip is decorative. */
export function NetChip({ on, small }: { on: boolean; small?: boolean }) {
  const px = small ? 15 : 19;
  return (
    <span className={`pf-chip pf-net cp-netchip${small ? " s" : ""}${on ? "" : " off"}`} aria-hidden="true">
      <svg width={px} height={px} viewBox="0 0 24 24"><path d={SHIELD} /><path className="ck" d="M8.5 12 L11 14.5 L15.5 9.5" /><path className="sl" d="M4 4 L20 20" /></svg>
    </span>
  );
}
export { Chip };

/** "497 stocks" for the Which stocks row; a list's size is known only inside the picker. */
const uniCount = (eff: Settings) => { const u = fromSettings(eff); return u.mode === "list" ? "Your checked list" : stocksWord(count(u, [])); };

export function SettingRow({ f, ctx }: { f: ProfileField; ctx: RowCtx }) {
  const id = useId();
  const v = ctx.eff[f.key];
  const unused = rowOf(f.key)?.unused;   // Emergency stops: neither rule uses stop orders, so it stays closed whatever the server says
  const live = f.live && !unused;
  const lock = !live || ctx.busy;
  const lv: Level = levelOf(ctx.eff);
  const was = ctx.base && JSON.stringify(ctx.base[f.key] ?? null) !== JSON.stringify(v ?? null) ? show(f, ctx.base[f.key]) : null;
  const off = isOff(f, v);
  const warnOff = off && (f.is_net || f.key === "market_filter") && !!risk(f);
  const riskId = `${id}-risk`;
  const err = ctx.errors[f.key];
  const set = (x: Json) => { if (!lock) ctx.set(f.key, x); };
  const labelId = `${id}-l`;

  let control: ReactNode = null;
  let head: ReactNode = null;
  if (is(f, "bool")) {
    head = <Toggle name={label(f)} on={v !== false} disabled={lock} describedBy={warnOff ? riskId : undefined} onChange={(on) => set(on)} />;
  } else if (is(f, "number") || is(f, "int")) {
    if (f.off_ok) head = <Toggle name={`${label(f)} on`} on={!off} disabled={lock} describedBy={warnOff ? riskId : undefined}
      onChange={(on) => { ctx.invalid(f.key, false); set(on ? onValue(f, lv) : null); }} />;
    control = off
      ? <p className="cp-offval muted num">off</p>
      : <Slider f={f} value={typeof v === "number" ? v : onValue(f, lv)} disabled={lock} labelId={labelId} error={err}
          onValue={(n) => set(n)} onBad={(b) => ctx.invalid(f.key, b)} />;
  } else if (is(f, "enum") && f.key === "rule") {
    control = (
      <>
        <RadioGroup<string> labelledBy={labelId} className="cp-cards" optClass="cp-card" value={typeof v === "string" ? v : null}
          onChange={(x) => set(x)}
          options={(f.options ?? []).map((o) => ({ value: o, label: optionLabel(f, o), disabled: lock,
            content: <><b>{optionLabel(f, o)}</b>{optSentence(f, o)}</> }))} />
        {/* docs/api/profiles.md, "Custom's stocks, rule and replays": a run keeps its rule while it holds that rule's stocks */}
        <p className="muted cp-sent">A run that holds stocks keeps the rule that bought them. Save another rule here and that run buys nothing more: start a new run to use it.</p>
      </>
    );
  } else if (is(f, "enum") && f.key === "universe") {
    control = (
      <button type="button" className="cp-unirow" disabled={lock || !ctx.openUniverse} onClick={() => ctx.openUniverse?.()} aria-describedby={labelId}>
        <span><b>{universeWords(ctx.eff)}</b><span className="muted num">{uniCount(ctx.eff)}</span></span><Go />
      </button>
    );
  } else if (is(f, "enum")) {
    control = (
      <RadioGroup<string> labelledBy={labelId} className="seg cp-seg" value={typeof v === "string" ? v : null} onChange={(x) => set(x)}
        options={(f.options ?? []).map((o) => ({ value: o, label: optionLabel(f, o), disabled: lock }))} />
    );
  }

  return (
    <div className={`cp-row${was ? " is-changed" : ""}${live ? "" : " is-soon"}${err ? " is-bad" : ""}`} data-key={f.key}
      aria-disabled={live ? undefined : true} inert={!live || undefined}>
      <div className="cp-row-head">
        {f.is_net && !unused && <NetChip on={!off} small />}
        <span className="cp-row-name"><b id={labelId}>{label(f)}</b>
          <span className="muted cp-sent">{live ? sentence(f) : <>{sentence(f)} <span className="cp-soon">{unused ? `${unused}.` : SOON}</span></>}</span></span>
        {head}
      </div>
      {control}
      {was !== null && <span className="cp-was num">was {was}</span>}
      {err && (off || !(is(f, "number") || is(f, "int"))) ? <span className="cp-err" role="alert">{err}</span> : null}
      {warnOff && <div id={riskId} className="cp-risk"><b>Net off.</b> {risk(f)}{!ctx.base || was !== null ? " Nothing is saved yet." : ""}</div>}
    </div>
  );
}

function optSentence(f: ProfileField, o: string) {
  const s = WORDS[f.key]?.options?.[o]?.sentence;
  return s ? <span className="muted">{s}</span> : null;
}

/** The lock glyph of "Always on" rows (decorative: the words say it). */
const Lock = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
    <rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" />
  </svg>
);

/** One group's rows, in the capability list's order. */
export function GroupRows({ g, ctx }: { g: Group; ctx: RowCtx }) {
  const map = fieldMap(ctx.caps);
  const rows = g.keys.map((k) => map.get(k)).filter((f): f is ProfileField => !!f && (hasSwitch(f) || f.type !== "symbols"));
  return <div className="cp-rows">{rows.map((f) => <SettingRow key={f.key} f={f} ctx={ctx} />)}</div>;
}

export function AlwaysOnList({ items }: { items: AlwaysOn[] }) {
  return (
    <ul className="cp-always">
      {items.map((a) => (
        <li key={a.key}><span className="cp-lock"><Lock /> Always on</span><b>{a.label}</b><span className="muted">{a.help}</span></li>
      ))}
    </ul>
  );
}

/** "4 of 4 on" with the warning glyph and tone when a net in the group is off (never the colour alone). */
export function Count({ caps, g, eff }: { caps: Capabilities; g: Group; eff: Settings }) {
  const c = groupCount(caps, g, eff);
  return <span className={`cp-count${c.warn ? " warn" : g.id === "nets" ? " on" : ""}`}>{c.warn && <span aria-hidden="true">! </span>}{c.text}{c.warn && <span className="sr-only"> (a safety net is off)</span>}</span>;
}

