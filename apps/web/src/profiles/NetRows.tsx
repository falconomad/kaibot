// Profiles v1 section 3.2: groups 1-6 of lib/safetynets.ts as headed lists. Used by the kaibo default sheet and by
// Guided's and Flexible's "everything else" fold. Each row: the name, the value at the level (tabular figures), the
// sentence; safety nets carry "On · locked"; a setting the profile lets the owner choose carries "yours to set".
import { NAME } from "../brand/brand";
import type { Level } from "../lib/api";
import { ALWAYS_ON, GROUPS } from "../lib/safetynets";
import { Chip } from "./Picker";
import { GROUP_ICON } from "./groupicons";
export { GROUP_ICON } from "./groupicons";
import type { ProfileKind } from "./types";

export function Lock() {
  return <svg className="pf-lock" width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" /></svg>;
}

export function NetRows({ level, yours = [], off = [], kind = "default" }: { level: Level; yours?: string[]; /** the owner's own settings that are off now */ off?: string[]; kind?: ProfileKind }) {
  return (
    <div className={`pf-groups pf-k-${kind}`}>
      {GROUPS.map((g) => (
        <section key={g.id} aria-labelledby={`pf-g-${g.id}`} className={`pf-gcard pf-g-${g.id}`}>
          <h3 id={`pf-g-${g.id}`} className="pf-grp"><Chip d={GROUP_ICON[g.id]} small />{g.title}</h3>
          <ul className="pf-rows">
            {g.rows.map((r) => (
              <li key={r.key} className="pf-row">
                <b className="pf-row-name">{r.name}</b>
                <b className="pf-row-val num">{off.includes(r.key) ? "off" : r.value(level)}</b>
                <span className="pf-row-sent">{off.includes(r.key) ? r.offSentence ?? r.sentence : r.sentence}</span>
                {yours.includes(r.key) ? <span className="pf-tag yours">yours to set</span>
                  : r.unused ? <span className="pf-tag unused">{r.unused}</span> : g.id === "nets" ? <span className="pf-tag"><Lock /> On · locked</span> : null}
              </li>
            ))}
          </ul>
        </section>
      ))}
      <section className="pf-gcard pf-g-nets pf-always" aria-labelledby="pf-g-always">
        <h3 id="pf-g-always" className="pf-grp"><Chip d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" small />Always on</h3>
        <p className="pf-row-sent">These keep {NAME} honest. No profile can switch them off, Custom included.</p>
        <ul>{ALWAYS_ON.map((a) => <li key={a}><Lock /> {a}</li>)}</ul>
      </section>
    </div>
  );
}
