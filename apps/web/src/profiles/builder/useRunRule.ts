// The running Custom rule as the current rule's page says it: its name, its facts and its steps, each in the saved rule page's
// own sentence. For both apps.
import type { RuleFacts } from "../../lib/rulesview";
import { effective } from "../custom/model";
import { asSaved } from "../custom/universe";
import { useLists } from "../custom/useUniverse";
import type { RunProfile } from "../types";
import { STEPS, lines } from "./model";
import { useBuilderCapsQuery } from "./useBuilder";

export type RunRuleProfile = NonNullable<RunProfile["profile"]>;
const DECIDES: Record<string, string> = { weekly: "Weekly", two_weeks: "Every 2 weeks", monthly: "Monthly", quarterly: "Quarterly" };
/** `rule` null while the settings are read, when that failed (`error`), or when the server lists none. */
export function useRunRule(p: RunRuleProfile): { rule: RuleFacts | null; pending: boolean; error: unknown; retry: () => void } {
  const q = useBuilderCapsQuery(), all = useLists().data;
  if (!q.data) return { rule: null, pending: q.pending, error: q.error ?? new Error("the rule settings are not in the database yet"), retry: q.refetch };
  const eff = effective(q.data, p.current.settings), words = lines(q.data, eff, asSaved(eff, all ?? [], !!all));
  return { pending: false, error: null, retry: q.refetch, rule: { name: p.name, holds: `Up to ${Number(eff.max_names) || 0}`, decides: DECIDES[String(eff.schedule)] ?? "Not known",
    rows: STEPS.slice(0, 10).map((s) => ({ icon: s.icon, tone: "violet", title: s.name, sub: words[s.id].long })) } };
}
