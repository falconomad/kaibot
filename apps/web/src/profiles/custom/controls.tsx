// The Custom profile's controls (#1913, profiles_v1.md 3.6 and 6): one row per setting, drawn from the server's
// capability list. Switches for nets and on/off limits, sliders with a number twin for values, segmented controls for
// choices, choice cards for the rule. A setting the engine does not read yet (`live: false`) is greyed and inert with
// "arrives with the next kaibo release"; it is never hidden and never active.
import { useId, type ReactNode } from "react";
import { Go } from "../../components/Signs";
import { RadioGroup } from "../../components/ConfigControls";
import { Slider, Toggle } from "./inputs";
import { RULE_NOTE, SOON, optionSentence, riskTail, rowState, uniCount, type RowCtx } from "./rowstate";
export { SOON, type RowCtx } from "./rowstate";
import type { Json, ProfileField } from "./contract";
import {
  is, label, onValue, optionLabel, risk, sentence,
  universeWords,
} from "./model";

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

export function SettingRow({ f, ctx }: { f: ProfileField; ctx: RowCtx }) {
  const id = useId();
  const { v, unused, live, lock, lv, was, off, warnOff } = rowState(f, ctx);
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
        <p className="muted cp-sent">{RULE_NOTE}</p>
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
          <span className="muted cp-sent">{live ? sentence(f, ctx.eff) : <>{sentence(f, ctx.eff)} <span className="cp-soon">{unused ? `${unused}.` : SOON}</span></>}</span></span>
        {head}
      </div>
      {control}
      {was !== null && <span className="cp-was num">was {was}</span>}
      {err && (off || !(is(f, "number") || is(f, "int"))) ? <span className="cp-err" role="alert">{err}</span> : null}
      {warnOff && <div id={riskId} className="cp-risk"><b>Net off.</b> {risk(f)}{riskTail(ctx, was)}</div>}
    </div>
  );
}

function optSentence(f: ProfileField, o: string) {
  const s = optionSentence(f, o);
  return s ? <span className="muted">{s}</span> : null;
}
