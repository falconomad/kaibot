// The builder's frame: on a computer the twelve steps stand beside the page, on a phone they are one button away ("Step 3 of
// 12"); both show the safety nets' state and keep Back and Next at the bottom.
import type { ReactNode } from "react";
import type { Settings } from "../custom/contract";
import { Icon, ICON } from "../custom/icons";
import type { ListRef } from "../custom/universe";
import { FIRST, NOT_REAL, example, exampleFoot, exampleHead } from "./example";
import { ICONS, PARTS, STEPS, type Line, type StepId } from "./model";
import { Card, Mark, StockRow, Wall } from "./Parts";
import { netWord } from "./words";

export function NetWord({ off }: { off: number }) {
  return <span className={`bld-nets${off ? " off" : ""}`} role="status"><Icon d={off ? ICON.shieldoff : ICONS.safety} size={17} />{netWord(off)}</span>;
}
export function Rail({ at, seen, words, go }: { at: number; seen: number; words: Record<StepId, Line>; go: (i: number) => void }) {
  return (
    <nav className="bld-rail" aria-label="Steps">{PARTS.map((p) => (
      <div key={p.name}><span className="bld-rail-h">{p.name}</span>{STEPS.slice(p.from, p.to).map((s, j) => { const i = p.from + j; return (
        <button key={s.id} type="button" className={`bld-h-${s.id}${i === at ? " cur" : i < seen ? " done" : ""}`} aria-current={i === at ? "step" : undefined} aria-label={`Step ${i + 1}: ${s.name}. ${words[s.id].short}`} onClick={() => go(i)}>
          <span className="bld-node" aria-hidden="true"><Icon d={s.icon} size={17} /></span><span className="bld-words"><b>{s.name}</b><span className="muted">{words[s.id].short}</span></span></button>); })}</div>))}
    </nav>
  );
}
export function AllSteps({ words, go }: { words: Record<StepId, Line>; go: (i: number) => void }) {
  return <>{PARTS.map((p) => (
    <section key={p.name} className="bld-part" aria-label={p.name}><h2>{p.name}</h2><ul className="bld-card bld-steps">{STEPS.slice(p.from, p.to).map((s, j) => (
      <li key={s.id} className={`bld-h-${s.id}`}><button type="button" onClick={() => go(p.from + j)}><Mark d={s.icon} size={36} /><span className="bld-words"><b>{s.name}</b><span className="muted">{words[s.id].short}</span></span><Icon d={ICONS.go} size={16} className="bld-go" /></button></li>))}</ul></section>))}</>;
}

export function Would({ eff, lists, wide, hold = false }: { eff: Settings; lists: ListRef[]; wide: boolean; hold?: boolean }) {
  const x = example(eff, lists, hold);
  if (!x.symbols.length) return null;
  const head = exampleHead(hold ? "Could hold" : "What it would pick", x.n);
  if (!wide) return <Card title={head}><Wall symbols={x.symbols.slice(0, FIRST)} /><p className="muted bld-cap">{exampleFoot(x.n)}</p></Card>;
  return <Card title={head}><ol className="bld-stocks">{x.symbols.slice(0, 6).map((s, i) => <StockRow key={s} s={s} n={i + 1} size={36} end={<b className="num">{x.share}</b>} />)}</ol>{x.symbols.length > 6 && <Wall symbols={x.symbols.slice(6, 26)} size={36} />}<p className="muted bld-cap">{NOT_REAL}</p></Card>;
}

export const StepRows = ({ words, edit, from = 0, to = 11 }: { words: Record<StepId, Line>; edit?: (i: number) => void; from?: number; to?: number }) => (
  <ul className="bld-does">{STEPS.slice(from, to).map((s, j) => <li key={s.id} className={`bld-h-${s.id}`}><Mark d={s.icon} size={36} /><span className="bld-words"><b>{s.name}</b><span className="muted">{words[s.id].long}</span></span>{edit && <button type="button" aria-label={`Edit ${s.name}`} onClick={() => edit(from + j)}>Edit</button>}</li>)}</ul>
);
export function StepBoard({ words, edit }: { words: Record<StepId, Line>; edit: (i: number) => void }): ReactNode {
  return <div className="bld-board">{PARTS.map((p) => <div key={p.name}><h2>{p.name}</h2>{STEPS.slice(p.from, Math.min(p.to, 11)).map((s, j) => (
    <button key={s.id} type="button" className={`bld-card bld-h-${s.id}`} onClick={() => edit(p.from + j)} aria-label={`Edit ${s.name}: ${words[s.id].long}`}><span className="bld-line"><Mark d={s.icon} size={36} /><b>{s.name}</b><Icon d={ICONS.go} size={16} className="bld-go" /></span><span className="muted">{words[s.id].long}</span></button>))}</div>)}</div>;
}
