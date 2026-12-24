// Help, "How kaibo decides" (#724, ticket 8.6 of the second audit; clean-up, owner-approved 22 Dec 2026): seven marks on one
// path in plain words; a tap opens the full text. Words that do not advise: it says what kaibo does, never what anyone
// should do. The words: lib/helpwords.ts.
//
// Third audit, W-2 (28 Nov 2026): nothing on this page states a stop order as a fixed fact: steps 1, 6 and 7 read what the
// holdings have from the book's own stop state (RunCtx.stops, lib/stopfacts.ts). No query of its own: the shell has read
// the book already. Without it (the book not read yet) the page says that it does not know.
import "./how.css";
import { QueryClientContext } from "@tanstack/react-query";
import { useContext, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { Back } from "../components/Back";
import { ListCard, ListLoading, ListRow, SectionHead } from "../components/Cards";
import { Sheet } from "../components/Sheet";
import type { RunCtx } from "../components/Shell";
import { TILE_ICON } from "../components/Tiles";
import { HELP_FOOT, HELP_LEAD, LOOK, WORDS, newsMode, steps } from "../lib/helpwords";
import type { Health } from "../lib/api";
import { UNKNOWN_STOPS } from "../lib/stopfacts";
import { NAME } from "../brand/brand";
import { DEST } from "../routes";

export function HowItDecides() {
  const ctx = useOutletContext<RunCtx | undefined>(), stops = ctx?.stops ?? UNKNOWN_STOPS, news = newsMode(useContext(QueryClientContext)?.getQueryData<Health>(["health"])?.events), all = steps(stops, news), filling = !!ctx?.filling;
  const [open, setOpen] = useState<number | "words" | null>(null);
  const step = typeof open === "number" ? all[open] : null;
  return (
    <>
      {/* N7-7 (#1606): the page is "Help" everywhere (More, the footer, the menu, the browser title); its first topic is
          how kaibo decides */}
      <Back to="/more" label="More" phone><h1 className="page-title">Help</h1></Back>
      <p className="muted how-lead">{HELP_LEAD}</p>
      {filling ? <ListLoading rows={7} label={`Loading: ${HELP_LEAD}`} /> : <><ol className="lc how-path" aria-label={HELP_LEAD}>
        {all.map((s, i) => { const [tone, icon] = LOOK[i]; return (
          <li key={s.h} className={`tn-${tone}`}><button type="button" aria-haspopup="dialog" onClick={() => setOpen(i)}>
            <span className="how-mark" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24"><path d={TILE_ICON[icon]} /></svg></span>
            <span className="lc-words"><b>{s.h}</b><span className="lc-sub">{s.s}</span></span></button></li>); })}
      </ol>
      <SectionHead>More</SectionHead>
      <ListCard>
        <ListRow icon="book" tone="blue" title="The words" sub={`What ${NAME}'s terms mean`} onPress={() => setOpen("words")} />
        <ListRow icon="sliders" tone="violet" title="The rule it runs" sub="What it buys and when it sells" to={DEST.rule} />
        <ListRow icon="clock" tone="cyan" title="What it did today" sub="Activity" to="/activity" />
        <ListRow icon="safety" tone="green" title="Whether it is running and safe" sub="Safety" to="/safety" />
      </ListCard>
      <p className="lc-note">{HELP_FOOT}</p></>}
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={open === "words" ? "The words" : step?.h ?? ""}>
        {step?.p.map((t) => <p key={t}>{t}</p>)}
        {open === "words" && <dl className="how-words">{WORDS.map(([w, t]) => <div key={w}><dt>{w}</dt><dd>{t}</dd></div>)}</dl>}
      </Sheet>
    </>
  );
}
