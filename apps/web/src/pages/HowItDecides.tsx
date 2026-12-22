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
import { Link, useOutletContext } from "react-router-dom";
import { NAME } from "../brand/brand";
import type { RunCtx } from "../components/Shell";
import { TEST_PHASE } from "../lib/explain";
import { FAILSAFE_TEXT, FAILSAFE_UNDONE, type StopFacts, UNKNOWN_STOPS, keepsStops, salesLine, stopSection } from "../lib/stopfacts";

export function steps(f: StopFacts): { h: string; p: string[] }[] {
  return [
    { h: "1. It looks at yesterday's closing prices", p: [
      `After each close ${NAME} fetches the day's closing prices for the stocks it follows. Until they are in, it makes no new decision. ${salesLine(f)}`,
      "It uses only prices that were known at the time of the decision, never a later one." ] },
    { h: "2. One rule picks the stocks", p: [
      "The rule running on paper is Trend momentum: it holds the stocks with the strongest steady uptrends and replaces them as the list changes. It decides on a fixed day of the week, not every day.",
      "The rule is a written formula. A language model never picks a stock, a price, a size, a stop or the moment to sell." ] },
    { h: "3. Fixed limits decide how much", p: [
      // #1334 g: the live rule's limits (W4-05), not the retired day rules' daily stop
      "Every order passes a set of checks before it can go out: how much one stock may take of the pot, how much one sector and the whole book may hold, and how far the book may fall from its peak before the rule ends. Your level sets these.",
      "If a check fails, the order is made smaller or not sent. The limits can only be tightened, never loosened by the engine." ] },
    { h: "4. A reviewer can only say no", p: [
      "Before the open a language model reads the news of the planned buys. It may hold back a buy or halve it, and nothing else. Its verdicts are recorded either way." ] },
    { h: "5. Orders go out near the close", p: [
      "The day's buys and sells are sent shortly before the market closes, so they trade near the closing price. An order the market does not fill by 16:00 ET expires, and the next session decides again." ] },
    (() => {
      const s = stopSection(f);
      return { h: s.h, p: [...s.p,
        // "the book's end rule": what this page said as "the stop line", which next to the words "stop order" read as a
        // per-stock stop; it is the book's line (lib/multiday.bookLine, measured on confirmed prices since #527)
        "The book's end rule and the P&L use confirmed closing prices. Live prices on screen are from one exchange and are for watching only."] };
    })(),
    { h: "7. When something is off, it stops buying", p: [
      `If its books and the broker disagree, its clock and the broker's differ, the paper account holds something ${NAME} did not place, or a limit is hit, ${NAME} stops new buys. It keeps selling by its rule${keepsStops(f)}. A halt shows as a red line on every page.`,
      `${FAILSAFE_TEXT}${f.byDesign.length ? ` ${FAILSAFE_UNDONE}` : ""}` ] },
  ];
}

/** #1334 h: the five steps in a word each, the page's picture. */
export const STRIP = ["Closing prices", "One rule picks", "Fixed limits", "News check (can only say no)", "Orders near the close"];

export function HowItDecides() {
  const stops = useOutletContext<RunCtx | undefined>()?.stops ?? UNKNOWN_STOPS;
  return (
    <>
      {/* N7-7 (#1606): the page is "Help" everywhere (More, the footer, the menu, the browser title); its first topic is
          how kaibo decides */}
      <h1 className="page-title">Help</h1>
      <p className="muted" style={{ margin: "0 0 var(--sp-3)" }}>How {NAME} decides, in five steps.</p>
      {/* #1334 h: the whole page in five boxes first; #1334 f: the steps start right away, the test phase note is at the end */}
      <ol className="how-strip" aria-label="In five steps">
        {STRIP.map((x) => <li key={x}>{x}</li>)}
      </ol>
      {steps(stops).map((s) => (
        <section key={s.h} className="card" aria-label={s.h}>
          <h2 style={{ margin: "0 0 var(--sp-2)" }}>{s.h}</h2>
          {s.p.map((t) => <p key={t} style={{ margin: "0 0 var(--sp-2)" }}>{t}</p>)}
        </section>
      ))}
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Paper trading only: simulated money, a paper account at the broker. {TEST_PHASE.text}</p>
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>
        What it did today is on <Link to="/activity">Activity</Link>; whether it is running and safe is on <Link to="/safety">Safety</Link>.
      </p>
    </>
  );
}
