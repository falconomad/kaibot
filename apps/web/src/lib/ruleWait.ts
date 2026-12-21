// B7-5 (#1622): the time a locked rule has waited for its test. Its own file so only the rule's page loads it.
import { ageWords } from "./freshness";
import { dateWord } from "./fmt";
import { expectedBy, nyDay, type StoredRule } from "./rules";

/** B7-5 (#1622): how long a locked rule has waited for its result ("Waiting 2 h so far, since it was locked Thu 17 Dec."),
 *  and, once the expected weekday has gone by in New York, that it is late and still in the queue. Null when the rule is
 *  not waiting or its lock time is not known. */
export function waitedLine(r: StoredRule, now = Date.now()): string | null {
  if (r.state !== "queued" && r.state !== "testing") return null;
  const t = r.frozenAt ? Date.parse(r.frozenAt) : NaN;
  if (Number.isNaN(t)) return null;
  const line = `Waiting ${ageWords(now - t)} so far, since it was locked ${dateWord(r.frozenAt!)}.`;
  const by = r.state === "queued" ? expectedBy(r.frozenAt) : null;
  return by && nyDay(new Date(now)) > by ? `${line} That is later than expected: the test has not run yet, and the rule is still in the queue.` : line;
}
