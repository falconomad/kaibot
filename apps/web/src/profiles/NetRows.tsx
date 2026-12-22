// Profiles v1 section 3.2: groups 1-6 of lib/safetynets.ts as headed lists. Used by the kaibo default sheet and by
// Guided's and Flexible's "everything else" fold. Each row: the name, the value at the level (tabular figures), the
// sentence; safety nets carry "On · locked"; a setting the profile lets the owner choose carries "yours to set".
import { NAME } from "../brand/brand";
import type { Level } from "../lib/api";
import { ALWAYS_ON, GROUPS, type GroupId } from "../lib/safetynets";
import { Chip } from "./Picker";
import type { ProfileKind } from "./types";

/** The groups' icons (COLOURS.md 3): stocks, buy, sell, gauge, shield; safety nets in the green "net on" tone. */
export const GROUP_ICON: Record<GroupId, string> = {
  stocks: "M12 4 L20 8.5 L12 13 L4 8.5 Z M4 12.5 L12 17 L20 12.5 M4 16.5 L12 21 L20 16.5",
  buys: "M12 4 V16 M7 11.5 L12 16.5 L17 11.5 M5 20.5 H19",
  sells: "M12 17 V5 M7 9.5 L12 4.5 L17 9.5 M5 20.5 H19",
  limits: "M4.5 18 A9 9 0 1 1 19.5 18 M12 14 L16 9.5 M12 13 A1.5 1.5 0 1 0 12 16 A1.5 1.5 0 1 0 12 13",
  nets: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
};

export function Lock() {
  return <svg className="pf-lock" width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" /></svg>;
}

export function NetRows({ level, yours = [], kind = "default" }: { level: Level; yours?: string[]; kind?: ProfileKind }) {
  return (
    <div className={`pf-groups pf-k-${kind}`}>
      {GROUPS.map((g) => (
        <section key={g.id} aria-labelledby={`pf-g-${g.id}`} className={`pf-gcard pf-g-${g.id}`}>
          <h3 id={`pf-g-${g.id}`} className="pf-grp"><Chip d={GROUP_ICON[g.id]} small />{g.title}</h3>
          <ul className="pf-rows">
            {g.rows.map((r) => (
              <li key={r.key} className="pf-row">
                <b className="pf-row-name">{r.name}</b>
                <b className="pf-row-val num">{yours.includes(r.key) ? "yours" : r.value(level)}</b>
                <span className="pf-row-sent">{r.sentence}</span>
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
