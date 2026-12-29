// One side run in a list: the switcher's sheet and Settings, Runs. One that is over says why and when (R8-APP-4).
import { ListRow } from "../components/Cards";
import { dateWord } from "../lib/fmt";
import { RunBadge } from "./Badge";
import { KIND_COLOUR } from "./colour";
import { Ill } from "./Picker";
import { kindChip } from "./runs";
import { firstNumbers, pctWords, sideEnd, sideWords } from "./side";
import type { ProfileKind, SideRun } from "./types";
import "./runmenu.css";

export const picture = (kind: ProfileKind) => <span className={`rm-ill ${KIND_COLOUR[kind]}`} aria-hidden="true"><Ill kind={kind} /></span>;

/** Its profile, its badges, and its last evening's change with its date, or when its first numbers come; once over, its whole change. */
export function SideRow({ r, open }: { r: SideRun; open: () => void }) {
  const end = sideEnd(r), pct = end ? r.total_change_pct : r.day_change_pct, words = pctWords(pct);
  return <ListRow testID="run-row" lead={picture(r.profile.kind)} title={r.profile.name} onAct={open}
    sub={<>{kindChip(r.profile.kind, r.level)}<span className="sr-only">. {sideWords(r)}.</span>{end && <><br />{end}</>}
      {(r.nets_off.length > 0 || r.market_filter_off) && <span className="rm-badges">{r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}{r.market_filter_off && <RunBadge kind="filter" />}</span>}</>}
    end={<span className="rm-end">{r.last_session === null ? <span className="lc-sub">{firstNumbers(r)}</span>
      : words ? <span className={`rm-pill num ${(pct ?? 0) >= 0 ? "gain" : "loss"}`}>{words} {end ? "in all" : `on ${dateWord(r.last_session)}`}</span> : null}</span>} />;
}
