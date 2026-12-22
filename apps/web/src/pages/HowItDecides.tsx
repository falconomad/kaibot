// "How kaibo decides" (#724, ticket 8.6 of the second audit): one page in plain words, for the owner who wants the
// whole picture without the Engine page's detail. Lazy (routes.ts); only the shared card and heading classes, so no CSS
// of its own. Words that do not advise (docs/design/ui_after_engine_v3.md, section 5): it says what kaibo does, never
// what anyone should do.
//
// Third audit, W-2 (28 Nov 2026): step 6 said "Every holding has a safety stop at the broker" while no holding had one
// (the running rule sells by its list; every position's stop state was `none_by_design`). Nothing on this page states
// a stop order as a fixed fact any more: steps 1, 6 and 7 read what the holdings have from the book's own stop state
// (RunCtx.stops, lib/stopfacts.ts). No query of its own: the shell has read the book already. Without it (the book not
// read yet) the page says that it does not know.
import "./how.css";
import { HELP_FOOT, HELP_LEAD, LOOK, STRIP, WORDS, steps } from "../lib/helpwords";
import { Link, useOutletContext } from "react-router-dom";
import { CardHead } from "../components/Tiles";
import type { RunCtx } from "../components/Shell";
import { UNKNOWN_STOPS } from "../lib/stopfacts";

export { STRIP, steps } from "../lib/helpwords";

export function HowItDecides() {
  const stops = useOutletContext<RunCtx | undefined>()?.stops ?? UNKNOWN_STOPS;
  return (
    <>
      {/* N7-7 (#1606): the page is "Help" everywhere (More, the footer, the menu, the browser title); its first topic is
          how kaibo decides */}
      <h1 className="page-title">Help</h1>
      <p className="muted" style={{ margin: "0 0 var(--sp-3)" }}>{HELP_LEAD}</p>
      {/* #1334 h: the whole page in five boxes first; #1334 f: the steps start right away, the test phase note is at the end */}
      <ol className="how-strip" aria-label="In five steps">
        {STRIP.map((x) => <li key={x}>{x}</li>)}
      </ol>
      <div className="how-cards">
        {steps(stops).map((s, i) => (
          <section key={s.h} className={`card ti-card tn-${LOOK[i % LOOK.length][0]}`} aria-label={s.h}>
            <CardHead icon={LOOK[i % LOOK.length][1]}>{s.h}</CardHead>
            {s.p.map((t) => <p key={t} style={{ margin: "0 0 var(--sp-2)" }}>{t}</p>)}
          </section>
        ))}
        <section className="card ti-card tn-violet" aria-label="The words">
          <CardHead icon="book">The words</CardHead>
          <dl className="how-words">{WORDS.map(([w, t]) => <div key={w}><dt>{w}</dt><dd>{t}</dd></div>)}</dl>
        </section>
      </div>
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>{HELP_FOOT}</p>
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>
        What it did today is on <Link to="/activity">Activity</Link>; whether it is running and safe is on <Link to="/safety">Safety</Link>.
      </p>
    </>
  );
}
