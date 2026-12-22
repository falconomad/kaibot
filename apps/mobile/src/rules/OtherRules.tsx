// "Other rules tested" (the web's Gate, embedded): the real-money review as the engine wrote it. Read-only; there is no
// go-live button anywhere.
import { useQuery } from "@tanstack/react-query";
import { View } from "react-native";
import { baseRule, engineDetail, experimentsFrom, findExperiment, multiDayFrom, type Experiment } from "@kaibot/shared/experiment";
import { V3_RULES, ruleName } from "@kaibot/shared/explain";
import { dateEt, day, money, timeBoth } from "@kaibot/shared/fmt";
import { acrossReleases, gateOverallText, gateRows, gateStatusText } from "@kaibot/shared/gateview";
import { BAR } from "@kaibot/shared/model";
import { STALE, poll } from "@kaibot/shared/poll";
import { REVIEW } from "@kaibot/shared/ruleEvidence";
import { experimentTag } from "@kaibot/shared/experiment";
import type { GateStrategy } from "@kaibot/shared/types";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Tag } from "../ui/Pill";
import { Skeleton } from "../ui/Skeleton";
import { ErrorState } from "../ui/States";
import { T } from "../ui/Text";
import { api } from "../webapi";
import { Disclosure, Note } from "./parts";

const TONE = { pass: "green", fail: "red", warn: "amber", muted: "grey" } as const;
export function OtherRules() {
  const t = useTheme(), { run, overview } = useRunCtx(), exps = experimentsFrom(engineDetail(overview?.heartbeat));
  const daily = new Set((multiDayFrom(engineDetail(overview?.heartbeat))?.rules ?? []).map((r) => baseRule(r.rule)));
  const q = useQuery({ queryKey: ["gate", run.id], queryFn: () => api.gate(run.id), staleTime: STALE.daily, ...poll(300_000) });
  if (q.isPending) return <Skeleton what="the real-money review" />;
  if (q.data === undefined) return <ErrorState compact what="The real-money review" error={q.error} retry={() => q.refetch()} />;
  const latest = q.data.latest, strategies = Object.entries(latest?.report.strategies ?? {}), across = acrossReleases(overview?.daily ?? [], q.data.history, latest);
  const fact = (k: string, v: string) => <View accessible style={{ flexDirection: "row", gap: t.space[3], paddingVertical: t.space[1] }}><Note style={{ flex: 1 }}>{k}</Note><T size="sm" weight="600" style={{ textAlign: "right", maxWidth: "55%" }}>{v}</T></View>;
  return (
    <>
      <T weight="600">{latest ? gateOverallText(latest.overall) : REVIEW.none}</T>
      {latest && <View>{fact("Closed trades on the current code", strategies.reduce((n, [, s]) => n + s.n_trades, 0).toLocaleString("en-US"))}
        {across && across.current !== null && fact("Sessions on the current code", `${across.current}${across.frozenSince ? ` (since ${dateEt(across.frozenSince)})` : ""}`)}
        {across && across.sessions > 0 && fact("Sessions in this run, all releases", `${across.sessions}${across.since ? ` since ${day(across.since)}` : ""} · ${across.releases} code version${across.releases === 1 ? "" : "s"}`)}</View>}
      <Note>{REVIEW.counts}</Note><T size="sm" weight="600">{REVIEW.noButton}</T>
      <T weight="600" accessibilityRole="header">The rules tested: the ten-year test</T>
      {V3_RULES.map((k) => <RuleName key={k} code={k} exp={findExperiment(k, exps)} />)}
      {latest && (strategies.length ? strategies.map(([k, s]) => <Disclosure key={k} title={`${ruleName(k)} · ${gateStatusText(s.status).label}`}><Strategy name={k} st={s} bookless={daily.has(baseRule(k)) || (V3_RULES as readonly string[]).includes(baseRule(k))} /></Disclosure>) : <Note>{REVIEW.empty}</Note>)}
      {q.data.history.length > 1 && <Disclosure title={`Verdict history · ${q.data.history.length} reports`}>
        {q.data.history.slice(0, 20).map((h) => <View key={h.id} accessible><T size="sm"><T size="sm" weight="600">{day(h.session)}</T>{` ${REVIEW.overall(h.overall)}`}</T><Note>{Object.entries(h.n_trades ?? {}).map(([k, n]) => `${ruleName(k)}: ${n}`).join(" · ")}</Note></View>)}</Disclosure>}
      <Disclosure title="How the day rules' pass mark was fixed">
        <T size="sm">{REVIEW.fixed(BAR)}</T>
        {latest && <T size="cap" tone="text2">{`Review for ${day(latest.session)} · computed ${timeBoth(latest.ts)}${latest.report.frozen_since ? ` · this version since ${dateEt(latest.report.frozen_since)}` : ""}`}</T>}
      </Disclosure>
    </>
  );
}
function RuleName({ code, exp }: { code: string; exp: Experiment | null }) {
  return <View accessible style={{ gap: 4 }}><T size="sm" weight="600">{ruleName(code)}</T>{exp && <Tag dashed>{experimentTag(exp)}</Tag>}</View>;
}
function Strategy({ name, st, bookless }: { name: string; st: GateStrategy; bookless: boolean }) {
  const t = useTheme(), s = gateStatusText(st.status), share = Math.min(st.n_trades / Math.max(st.n_trades + st.trades_to_go, 1), 1), ideas = Math.max(st.n_trials, 1), off = st.random_missing_days?.length ?? 0;
  const ink = { pass: t.c.up, fail: t.c.down, provisional: t.c.text2, unknown: t.c.text3, pending: t.c.text3 };
  return (
    <View testID={`gate-${name}`} style={{ gap: t.space[2] }}>
      <Tag tone={TONE[s.tone]}>{s.label}</Tag>
      {bookless ? <Note>{REVIEW.bookless}</Note> : <><Note>{`${st.n_trades.toLocaleString("en-US")} trades on the current code · ${money(st.pnl_usd)} after costs${st.trades_to_go > 0 ? ` · ${st.trades_to_go.toLocaleString("en-US")} more needed before it can pass` : ""}`}</Note>
        <View accessible accessibilityRole="image" accessibilityLabel={`${Math.round(share * 100)}% of the required trades`} style={{ height: 6, borderRadius: 3, backgroundColor: t.c.surface2, overflow: "hidden" }}><View style={{ height: 6, width: `${share * 100}%`, backgroundColor: t.c.text }} /></View></>}
      {st.kills.map((k) => <T key={k} size="sm" tone="down">{`Failed: ${k}`}</T>)}
      {gateRows(st).filter((r) => !(bookless && r.key === "trades")).map((r) => <View key={r.key} accessible style={{ flexDirection: "row", gap: t.space[3] }}><T size="cap" weight="600" style={{ width: 84, color: ink[r.state] }}>{REVIEW.state[r.state]}</T><View style={{ flex: 1 }}><T size="sm" weight="600">{r.label}</T><Note>{`now ${r.value} · pass mark ${r.limit}`}</Note></View></View>)}
      <T size="cap" tone="text2">{`${st.excluded_older_code > 0 ? `${st.excluded_older_code} older trades on earlier code don't count. ` : ""}${off ? `No random baseline for ${off} trading day(s), so that row stays unknown. ` : ""}Every test raises the pass mark: ${ideas} idea${ideas === 1 ? "" : "s"} tested so far.`}</T>
    </View>
  );
}
