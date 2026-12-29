// A rule's name with its tag. Apart from States.tsx: only pages opened later show it, never the first load.
import { STATUS_TAG, ruleName } from "../lib/rulenames";
import { ruleBadge, type Experiment } from "../lib/experiment";
import { experimentView } from "../lib/experimentwords";
import { ExperimentBadge, Whole } from "./Experiment";

/** A rule's plain name, with "retired, switched off" (or "test only") as a tag when it applies. A rule the engine
 *  runs as a paper experiment (#210) carries the experiment badge instead (with its cap and stop line if `limits`). */
/** `plain`: the experiment's label as words, not as the badge that opens a sheet. For a name that already sits inside a
 *  control (an accordion's summary): a button inside a control cannot be reached by keyboard or screen reader (#327). */
export function RuleName({ code, tag = true, exp, limits, plain }: { code: string; tag?: boolean; exp?: Experiment | null; limits?: boolean; plain?: boolean }) {
  const { st, text: txt, exp: e } = ruleBadge(code, exp);
  return (
    <span>{ruleName(code)}
      {tag && e && (plain ? <> <span className="tag exp-tag"><Whole text={experimentView(e).text} /></span></> : <> <ExperimentBadge e={e} limits={limits} /></>)}
      {tag && !e && txt && st && <> <span className={`tag ${STATUS_TAG[st]}`}>{txt}</span></>}
    </span>
  );
}
