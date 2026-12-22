// #1943: the five marks a rule's test is judged by, as the server sends them (kb_rule_result.result.marks, migration 0087;
// evaluation/rule_tests.py MARKS): true, false, or null when a mark could not be judged. Words only; the figures stay in
// the four tiles. S5 is not a fact about the list alone: it holds only when S1 to S4 all hold on the S&P 500 as it was.
import type { StoredRule } from "./rules";

export type MarkKey = "s1_after_costs" | "s2_doubled_costs" | "s3_chance" | "s4_luck" | "s5_point_in_time";
export type Marks = Partial<Record<MarkKey, boolean | null>>;
export interface MarkRow { id: string; title: string; met: boolean | null; ask: string; found: string }

const ROWS: { key: MarkKey; id: string; title: string; ask: string; yes: string; no: string }[] = [
  { key: "s1_after_costs", id: "S1", title: "After costs", ask: "It must beat the same amount in SPY, and the range luck allows must stay above zero.",
    yes: "It beat the same amount in SPY.", no: "It did not beat the same amount in SPY clearly enough." },
  { key: "s2_doubled_costs", id: "S2", title: "If costs were double", ask: "It must still be ahead when every trade costs twice as much.",
    yes: "Still ahead at doubled costs.", no: "Not ahead at doubled costs." },
  { key: "s3_chance", id: "S3", title: "Against random picks", ask: "It is compared with random portfolios that held the same number of stocks on the same days.",
    yes: "Ahead of the random portfolios more often than chance explains.", no: "Random portfolios did as well too often." },
  { key: "s4_luck", id: "S4", title: "More than luck", ask: "The bar rises with every idea tested.",
    yes: "More than luck would explain, counting the ideas tested.", no: "Within what luck would explain." },
  { key: "s5_point_in_time", id: "S5", title: "On the S&P 500 as it was", ask: "The four marks above must all hold on the stocks that were in the index on each day, never on a list chosen today.",
    yes: "All four hold on the index as it was each day.", no: "The four marks above do not all hold on the index as it was each day." },
];

export function marksFrom(raw: unknown): Marks | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const o = raw as Record<string, unknown>, out: Marks = {};
  for (const { key } of ROWS) if (key in o) out[key] = typeof o[key] === "boolean" ? (o[key] as boolean) : null;
  return Object.keys(out).length ? out : null;
}

/** The marks the result carries, in order; [] when it carries none (an earlier test): nothing is guessed. */
export function markRows(r: Pick<StoredRule, "fields" | "result">): MarkRow[] {
  const m = r.result?.marks;
  if (!m) return [];
  return ROWS.filter((x) => x.key in m).map((x) => {
    const met = m[x.key] ?? null;
    const list = x.key === "s5_point_in_time" && r.fields.universe === "list";
    return { id: x.id, title: x.title, met, ask: x.ask, found: met === null ? "This test could not judge it." : met ? x.yes : list ? "A hand-picked list is not the S&P 500 as it was on each day." : x.no };
  });
}
export const markWord = (met: boolean | null) => (met === null ? "not judged" : met ? "met" : "not met");
