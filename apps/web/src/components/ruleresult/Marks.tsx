// #1943: the five marks of a rule's test, each with its word (met, not met, not judged) and, when opened, what it asks and
// what the test found. The word carries the state; colour and the sign only repeat it.
import { markRows, markWord } from "../../lib/ruleMarks";
import type { StoredRule } from "../../lib/rules";

export function Marks({ rule }: { rule: StoredRule }) {
  const rows = markRows(rule);
  if (!rows.length) return null;
  return (
    <section className="card rr-marks" aria-labelledby="mk-h">
      <div className="rr-markhead"><h2 id="mk-h">The five marks</h2><span className="muted num">{rows.filter((r) => r.met).length} of {rows.length} met</span></div>
      {rows.map((r, i) => (
        <details key={r.id} className={r.met === null ? "na" : r.met ? "yes" : "no"}>
          <summary>
            <span className="rr-stamp" aria-hidden="true" style={{ animationDelay: `${i * 110}ms` }}>{r.met === null ? "–" : r.met ? "✓" : "✕"}</span>
            <span className="rr-markname"><b>{r.title}</b><span className="muted">{r.id}</span></span>
            <b className="rr-word">{markWord(r.met)}</b>
          </summary>
          <p>{r.found} <span className="muted">{r.ask}</span></p>
        </details>
      ))}
    </section>
  );
}
