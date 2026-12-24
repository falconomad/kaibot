// /rule/rules/:id (the web's RuleScreen): the page of an old rule card. One that was never tested opens as a new rule, its
// settings filled in to the twelve steps (owner, 23 Dec 2026: one builder). A rule that waits for or is in its test is read again every minute while the app is in front.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Redirect, useLocalSearchParams } from "expo-router";
import { useEffect, useRef } from "react";
import { NAME } from "@kaibot/shared/brand";
import { MIN } from "@kaibot/shared/poll";
import { asNewRule } from "@kaibot/shared/profiles/builder/paths";
import { type StoredRule, editable } from "@kaibot/shared/rules";
import { getRule } from "@kaibot/shared/rulesApi";
import { Screen } from "../ui/Screen";
import { Skeleton } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { RuleResult } from "./RuleResult";
import { Btn, Banner } from "./parts";
import { RULES } from "./nav";

const waiting = (r: StoredRule | null | undefined) => !!r && (r.state === "queued" || r.state === "testing");
export function RuleScreen() {
  const id = String(useLocalSearchParams<{ id: string }>().id), qc = useQueryClient();
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id), staleTime: 30_000, refetchInterval: (x) => (waiting(x.state.data) ? MIN : false), refetchIntervalInBackground: false });
  // when the result comes in while the page is open, the library learns it too
  const was = useRef<string | null>(null), state = q.data?.state ?? null;
  useEffect(() => { if (was.current && state && was.current !== state) void qc.invalidateQueries({ queryKey: ["rules"] }); was.current = state; }, [state, qc]);
  const back = { label: "Rules", to: RULES };
  if (q.isPending) return <Screen back={back}><Skeleton variant="detail" what="the rule" /></Screen>;
  if (q.data === undefined) return <Screen back={back}><Banner alert><T size="sm">{`Couldn't load this rule. ${NAME} keeps trading.`}</T><Btn label="Try again" onPress={() => { void q.refetch(); }} /></Banner></Screen>;
  if (!q.data) return <Screen back={back} title="Rule not found"><T tone="text2">This rule is not saved here. Rules kept on another device before the rule storage was ready stay on that device.</T></Screen>;
  return editable(q.data) ? <Redirect href={asNewRule(q.data.id) as never} /> : <RuleResult rule={q.data} refresh={() => q.refetch()} />;
}
