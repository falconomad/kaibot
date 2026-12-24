// The running Custom rule for the current rule's page (pages/Rule.tsx), a chunk of its own: only a Custom run needs it.
import type { ReactNode } from "react";
import { ListLoading } from "../../components/Cards";
import { ErrorState } from "../../components/States";
import type { RuleFacts } from "../../lib/rulesview";
import { useRunRule, type RunRuleProfile } from "./useRunRule";

export default function RunRule({ p, children }: { p: RunRuleProfile; children: (rule: RuleFacts) => ReactNode }) {
  const { rule, pending, error, retry } = useRunRule(p);
  return pending ? <ListLoading rows={5} label="Loading the rule" /> : rule ? children(rule) : <ErrorState what={`What ${p.name} does`} error={error} retry={retry} />;
}
