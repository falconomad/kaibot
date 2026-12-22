// /rule/rules/new and /rule/rules/:id (the web's RuleScreen): the builder for a draft, the page of a locked rule. A rule that
// waits for or is in its test is read again every minute while the app is in front.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { NAME } from "@kaibot/shared/brand";
import { MIN } from "@kaibot/shared/poll";
import { templateOf } from "@kaibot/shared/ruleTemplates";
import { type StoredRule, editable } from "@kaibot/shared/rules";
import { getRule } from "@kaibot/shared/rulesApi";
import { Button } from "../ui/Button";
import { Screen } from "../ui/Screen";
import { Skeleton } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { RuleBuilder } from "./RuleBuilder";
import { RuleResult } from "./RuleResult";
import { Banner } from "./parts";
import { RULES, take } from "./nav";

const waiting = (r: StoredRule | null | undefined) => !!r && (r.state === "queued" || r.state === "testing");
export function RuleScreen() {
  const p = useLocalSearchParams<{ id: string; list?: string }>(), id = String(p.id), isNew = id === "new", [with_] = useState(take), qc = useQueryClient();
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id), enabled: !isNew, staleTime: 30_000, refetchInterval: (x) => (waiting(x.state.data) ? MIN : false), refetchIntervalInBackground: false });
  // when the result comes in while the page is open, the library learns it too
  const was = useRef<string | null>(null), state = q.data?.state ?? null;
  useEffect(() => { if (was.current && state && was.current !== state) void qc.invalidateQueries({ queryKey: ["rules"] }); was.current = state; }, [state, qc]);
  if (isNew) return <RuleBuilder rule={null} draft={with_?.draft ?? null} template={with_?.draft ? null : templateOf(with_?.template)} startList={with_?.draft || with_?.template ? null : p.list ?? null} />;
  const back = { label: "Rules", to: RULES };
  if (q.isPending) return <Screen back={back}><Skeleton variant="detail" what="the rule" /></Screen>;
  if (q.data === undefined) return <Screen back={back}><Banner alert><T size="sm">{`Couldn't load this rule. ${NAME} keeps trading.`}</T><Button small label="Try again" onPress={() => { void q.refetch(); }} /></Banner></Screen>;
  if (!q.data) return <Screen back={back} title="Rule not found"><T tone="text2">This rule is not saved here. Rules kept on another device before the rule storage was ready stay on that device.</T></Screen>;
  return editable(q.data) ? <RuleBuilder key={q.data.id} rule={q.data} /> : <RuleResult rule={q.data} already={with_?.alreadyLocked === true} refresh={() => q.refetch()} />;
}
