// C7-2 (#1611): the "Start from" cards: each example's name, its idea and the rule in words. No figure about the past or
// the future on any card; starting from one makes an ordinary draft (every field marked "suggested"), and testing it
// uses one of the month's tests like any rule.
import { TEMPLATES, templateLine, type Template } from "../lib/ruleTemplates";

export const TEMPLATES_NOTE = "Each example only fills in the five fields: no example has been tested for you, and testing one uses one of your tests, like any rule.";

export function TemplateCards({ onPick, busy = null }: { onPick: (t: Template) => void; busy?: string | null }) {
  return (
    <ul className="rules-starters" aria-label="Examples to start from">
      {TEMPLATES.map((x) => (
        <li key={x.id}>
          <button type="button" className="rules-starter" disabled={busy !== null} onClick={() => onPick(x)}
            aria-label={`Start from: ${x.title}`} aria-describedby={`tpl-${x.id}`}>
            <b>{x.title}</b>
            <span className="muted rules-starter-idea">{x.idea}</span>
            <span id={`tpl-${x.id}`} className="rules-starter-line">{templateLine(x)}</span>
            {x.note && <span className="muted rules-starter-note">{x.note}</span>}
            <span className="rules-starter-go" aria-hidden="true">{busy === x.id ? "Starting…" : "Start from this ›"}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
