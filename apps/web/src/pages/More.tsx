// Page map v6 "More" (docs/design/page_map_v6.md section 2, #1600; the owner's decision of 17 Dec 2026): on phones,
// every destination that is not a tab: Results, Settings and Help, then Sign out. One card, the colour in the pictures
// (clean-up, owner-approved 22 Dec 2026).
import "../profiles/profiles.css";
import "./settings.css";
import { ListCard, ListRow } from "../components/Cards";
import { useRunCtx } from "../components/Shell";
import { Pic } from "../components/Tiles";
import { Ill } from "../profiles/Picker";
import { runFacts, useRunProfile } from "../profiles/runs";
import { signOutHere } from "../lib/signout";
import { NAME } from "../brand/brand";
import { DEST } from "../routes";

export function More() {
  const ctx = useRunCtx() as ReturnType<typeof useRunCtx> | undefined;
  const run = ctx?.run;
  const kind = runFacts(run ?? ({} as never), useRunProfile(run?.id, run?.kind === "paper").data).kind;
  return (
    <>
      <h1 className="page-title">More</h1>
      <nav aria-label="More pages" className="more-pages"><ListCard>
        <ListRow to={DEST.results} title="Results" sub="How it has done, week by week" lead={<Pic kind="bars" />} />
        <ListRow to="/settings" title="Settings" sub="Appearance, devices, people, sign-in, runs and profiles" lead={<span className={`pf-k-${kind}`}><Ill kind={kind} /></span>} />
        <ListRow to="/how" title="Help" sub={`How ${NAME} decides, and the words`} lead={<Pic kind="book" />} />
      </ListCard></nav>
      <ListCard><SignOutRow sub="Also turns off notifications on this device" /></ListCard>
      <p className="lc-note mid">Paper trading only · simulated money</p>
    </>
  );
}

/** W6-31 (#1599): also turns off this device's notifications. */
export const SignOutRow = ({ sub }: { sub: string }) => <ListRow icon="out" title="Sign out" sub={sub} onAct={() => { void signOutHere(); }} />;
