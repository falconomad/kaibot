// The builder's building blocks (approved designs, 23 Dec 2026): a card with a heading, the rows of custom/controls.tsx in
// it, choices as cards with an icon, and a switch that carries its own controls. Buttons are the app's own classes.
import { useId, type ReactNode } from "react";
import { RadioGroup } from "../../components/ConfigControls";
import { StockBadge } from "../../components/StockBadge";
import { shortName } from "../../lib/companies";
import type { Capabilities, ProfileField } from "../custom/contract";
import { SOON, SettingRow, type RowCtx } from "../custom/controls";
import { Icon } from "../custom/icons";
import { Toggle } from "../custom/inputs";
import { fieldMap, label, optionLabel, sentence, WORDS } from "../custom/model";
import type { ListRef } from "../custom/universe";
import type { useCustom } from "../custom/useCustom";
import { ICONS } from "./model";

/** What every step gets. `wide`: two columns and the rail; `go`: open a step. */
export interface B { caps: Capabilities; c: ReturnType<typeof useCustom>; ctx: RowCtx; busy: boolean; lists: ListRef[]; listsState: "loading" | "failed" | "ready"; wide: boolean; editing: boolean }

export const Mark = ({ d, size = 40 }: { d: string; size?: number }) => <span className="bld-mark" style={{ width: size, height: size }}><Icon d={d} size={Math.round(size * 0.5)} /></span>;
export const Tick = () => <span className="bld-tick" aria-hidden="true"><Icon d={ICONS.check} size={15} /></span>;
export const companyWord = (s: string) => shortName(s) ?? s;

export function Card({ title, sub, children, className }: { title?: string; sub?: string; children: ReactNode; className?: string }) {
  const id = useId();
  return (
    <section className={`bld-card${className ? ` ${className}` : ""}`} aria-labelledby={title ? id : undefined}>
      {title && <div className="bld-card-h"><h2 id={id}>{title}</h2>{sub && <p className="muted">{sub}</p>}</div>}
      {children}
    </section>
  );
}

export const field = (b: B, key: string): ProfileField | undefined => fieldMap(b.caps).get(key);
export const isLive = (b: B, key: string) => !!field(b, key)?.live;
export const Rows = ({ b, keys }: { b: B; keys: string[] }) => <>{keys.map((k) => field(b, k)).filter((f): f is ProfileField => !!f).map((f) => <SettingRow key={f.key} f={f} ctx={b.ctx} />)}</>;

export interface PickOpt { value: string; icon: string; title: string; sub?: string; disabled?: boolean; soon?: boolean }
/** One choice out of a few, each a card with an icon; the picked one has a border and a tick. */
export function Picks({ name, value, options, onPick }: { name: string; value: string | null; options: PickOpt[]; onPick: (v: string) => void }) {
  return (
    <RadioGroup<string> label={name} className="bld-picks" optClass="bld-pick" value={value} onChange={onPick}
      options={options.map((o) => ({ value: o.value, label: o.title, disabled: o.disabled || o.soon, description: o.soon ? SOON : o.sub,
        content: <><Mark d={o.icon} /><span className="bld-words"><b>{o.title}</b>{(o.sub || o.soon) && <span className="muted">{o.sub}{o.soon && <span className="cp-soon">{SOON}</span>}</span>}</span>{o.value === value && <Tick />}</> }))} />
  );
}
/** A setting that is one of a few, drawn as cards. */
export function Choice({ b, k, icons }: { b: B; k: string; icons: Record<string, string> }) {
  const f = field(b, k);
  if (!f) return null;
  return (
    <div className={f.live ? undefined : "bld-soon"} data-key={k} inert={!f.live || undefined}>
      <Picks name={label(f)} value={typeof b.ctx.eff[k] === "string" ? b.ctx.eff[k] as string : null} onPick={(v) => { if (f.live && !b.busy) b.ctx.set(k, v); }}
        options={(f.options ?? []).map((o) => ({ value: o, icon: icons[o] ?? ICONS.check, title: optionLabel(f, o), sub: WORDS[k]?.options?.[o]?.sentence, disabled: b.busy }))} />
      {!f.live && <p className="cp-soon">{SOON}</p>}
    </div>
  );
}
/** One of a few as a row of words, for a setting whose name stands above it already. */
export function Segment({ b, k, name, values }: { b: B; k: string; name?: string; values?: { value: string | number; label: string }[] }) {
  const f = field(b, k);
  if (!f) return null;
  const cur = b.ctx.eff[k];
  return (
    <RadioGroup<string | number> label={name ?? label(f)} className="seg cp-seg" value={typeof cur === "string" || typeof cur === "number" ? cur : null} onChange={(v) => { if (f.live && !b.busy) b.ctx.set(k, v); }}
      options={(values ?? (f.options ?? []).filter((o) => o !== "none").map((o) => ({ value: o, label: optionLabel(f, o) }))).map((o) => ({ ...o, disabled: !f.live || b.busy }))} />
  );
}
/** A row with a switch of its own and, while it is on, what belongs to it. `k`: the setting it stands for. */
export function Switched({ b, k, on, onChange, name, sub, risk, children }: { b: B; k: string; on: boolean; onChange: (on: boolean) => void; name?: string; sub?: string; risk?: string; children?: ReactNode }) {
  const f = field(b, k), id = useId();
  if (!f) return null;
  return (
    <div className={`cp-row${f.live ? "" : " is-soon"}`} data-key={k} aria-disabled={f.live ? undefined : true} inert={!f.live || undefined}>
      <div className="cp-row-head">
        <span className="cp-row-name"><b>{name ?? label(f)}</b><span className="muted cp-sent">{sub ?? sentence(f)}{!f.live && <> <span className="cp-soon">{SOON}</span></>}</span></span>
        <Toggle name={name ?? label(f)} on={on} disabled={!f.live || b.busy} describedBy={!on && risk ? id : undefined} onChange={onChange} />
      </div>
      {on && children}
      {!on && risk && <p id={id} className="cp-risk">{risk}</p>}
    </div>
  );
}

/** A stock in a list: its logo, ticker and name, and one button or figure. */
export const StockRow = ({ s, end, n, size = 40 }: { s: string; end?: ReactNode; n?: number; size?: number }) => (
  <li className="bld-stock">{n !== undefined && <span className="muted num bld-n">{n}</span>}<StockBadge symbol={s} size={size} /><span className="bld-words"><b className="num">{s}</b><span className="muted">{companyWord(s)}</span></span>{end}</li>
);
/** Logos next to each other, never over each other. */
export const Wall = ({ symbols, size = 40 }: { symbols: string[]; size?: number }) => <ul className="bld-wall">{symbols.map((s) => <li key={s} title={companyWord(s)}><StockBadge symbol={s} size={size} /><span className="sr-only">{s}</span></li>)}</ul>;
/** Logos that a tap takes out. */
export function Tiles({ name, symbols, remove, disabled, verb = "Take out", note }: { name: string; symbols: string[]; remove: (s: string) => void; disabled?: boolean; verb?: string; note?: (s: string) => string | null }) {
  return (
    <ul className="bld-tiles" aria-label={name}>
      {symbols.map((s) => { const n = note?.(s); return (
        <li key={s}><button type="button" className="bld-tile" disabled={disabled} aria-label={`${verb} ${s}${n ? `, ${n}` : ""}`} onClick={() => remove(s)}>
          <StockBadge symbol={s} size={48} /><b className={`num${n ? " muted" : ""}`} aria-hidden="true">{s}</b><span className="bld-tile-x" aria-hidden="true"><Icon d={ICONS.x} size={12} /></span>
        </button></li>); })}
    </ul>
  );
}
