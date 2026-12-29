// The Rules page (the web's pages/Rules.tsx): what runs today, New rule, the owner's own rules with the unfinished ones first,
// the old rule cards, which open as before and can be used as the start of a new rule, and the stock lists.
import { useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { engineDetail, experimentsFrom, findExperiment, multiDayFrom, noneActive } from "@kaibot/shared/experiment";
import { experimentView } from "@kaibot/shared/experimentwords";
import { type Draft, dropDraft, editKey, useDrafts } from "@kaibot/shared/profiles/builder/drafts";
import { NEW_RULE, asNewRule, goOn, savedPath } from "@kaibot/shared/profiles/builder/paths";
import { MAIN_RUN, notFinished } from "@kaibot/shared/profiles/builder/words";
import { useRunProfile } from "@kaibot/shared/profiles/runs";
import { useProfileList } from "@kaibot/shared/profiles/useProfileList";
import { discarded } from "@kaibot/shared/rules";
import { useRulesShape } from "@kaibot/shared/rulesshape";
import { runOver } from "@kaibot/shared/endline";
import { OWN_RULE, REPLAY_TAG, VIEW_ICON, currentRule, ownRuleNow, ruleRow } from "@kaibot/shared/rulesview";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CardChip, ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../ui/Cards";
import { ConfirmSheet } from "../ui/ConfirmSheet";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Ghost } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { Btn, Note } from "./parts";
import { RulesHead } from "./RulesHead";
import { LISTS, go, listHref, ruleHref } from "./nav";
import { useRulesLibrary } from "./useRulesLibrary";

const NO_RULES = "None yet. New rule takes you through it in 12 short steps, each already filled in.";
const MORE = "M5 11 a1 1 0 1 0 .01 0 Z M12 11 a1 1 0 1 0 .01 0 Z M19 11 a1 1 0 1 0 .01 0 Z";

export function RulesScreen() {
  const t = useTheme(), { run, overview } = useRunCtx(), lib = useRulesLibrary(), { list, besides, q } = useProfileList(), kept = useDrafts();
  const exp = findExperiment("trend_momentum", experimentsFrom(engineDetail(overview?.heartbeat)));
  // the unfinished rule whose question is open; it keeps its words while the sheet leaves
  const [drop, setDrop] = useState<Draft | null>(null), [ask, setAsk] = useState(false);
  const { refetch } = q;
  const mine = list.filter((p) => p.kind === "custom"), live = mine.find((p) => p.active_run_id !== null), fresh = kept.filter((d) => d.id === null);
  const rp = useRunProfile(run.id, run.kind === "paper"), over = runOver(overview, live?.active_run_id ?? null);
  const now = currentRule(run, live, rp.data, run.kind === "paper" && runOver(overview, run.id), over, noneActive(multiDayFrom(engineDetail(overview?.heartbeat))));
  const cards = (lib.data?.rules ?? []).filter((r) => !discarded(r)), lists = lib.data?.lists ?? [], count = mine.length + fresh.length;
  const shape = useRulesShape(q.isPending || lib.isPending ? null : [count, cards.length, lists.length || 1]);
  return (
    <Screen onRefresh={() => Promise.all([lib.refetch(), refetch()])} testID="rules">
      <RulesHead at="rules" />

      <ListCard label="Current rule">
        <ListRow to={live ? savedPath(live.id) : "/rule"} lead={<CardChip big icon={VIEW_ICON.trend} tone="violet" />} sub={live ? `Version ${live.version}` : now.own ? OWN_RULE.tag : run.kind !== "paper" ? REPLAY_TAG : exp ? experimentView(exp).text : "Paper only"}
          title={<><T size="cap" tone="text2">{now.word}</T>{q.isPending || (now.name === null && rp.isPending) ? <Ghost size="lg" weight="600">{MAIN_RUN}</Ghost> : <T size="lg" weight="600">{now.name ?? MAIN_RUN}</T>}</>} />
      </ListCard>
      <Button full primary label="New rule" icon={<Icon d="plus" size={18} color={t.c.onMain} />} onPress={() => go(NEW_RULE)} />

      {/* drawn once, whole; until then the same groups in grey, as long as the last time (lib/rulesshape.ts) */}
      {shape ? <>
        <SectionHead>My rules</SectionHead>
        {shape[0] ? <ListLoading rows={shape[0]} label="Loading your rules" /> : <Ghost size="cap">{NO_RULES}</Ghost>}
        {shape[1] > 0 && <><SectionHead>My old rule cards</SectionHead><ListLoading rows={shape[1]} label="Loading your old rule cards" /></>}
        <SectionHead>My stock lists</SectionHead><ListLoading rows={shape[2]} label="Loading your lists" />
      </> : <>
      <SectionHead count={count ? String(count) : undefined}>My rules</SectionHead>
      {q.isPending ? <ListLoading rows={2} label="Loading your rules" />
        : q.isError && !q.data && !fresh.length ? <StateCard icon="warn" tone="amber" title="Couldn't load your rules" action={<Btn label="Try again" onPress={() => { void refetch(); }} />}>{`${NAME} keeps trading.`}</StateCard>
        : !count ? <Note>{NO_RULES}</Note>
        : <ListCard label="My rules">
          {fresh.map((d) => <ListRow key={d.key} icon={VIEW_ICON.pen} tone="blue" title={d.name ?? "Unnamed rule"} sub={notFinished(d.seen)} to={goOn(d)} end={<T size="sm" weight="600" tone="accent">Go on</T>}
            extra={<Press onPress={() => { setDrop(d); setAsk(true); }} accessibilityLabel={`More for ${d.name ?? "the unnamed rule"}`} style={{ width: 48, alignItems: "center", justifyContent: "center" }}><Icon d={MORE} size={20} stroke={3} /></Press>} />)}
          {mine.map((p) => { const side = besides(p.id), edit = kept.some((d) => d.key === editKey(p.id) && d.base === p.version); return (
            <ListRow key={p.id} icon={VIEW_ICON.trend} tone="violet" title={p.name} to={savedPath(p.id)}
              sub={`${ownRuleNow(p.active_run_id !== null, side, over)} · version ${p.version}${edit ? " · changes not saved" : ""}`} />); })}
        </ListCard>}

      {/* after useRulesShape's wait each group still comes after the ones above it (owner, 24 Dec 2026) */}
      {q.isPending ? null : lib.isPending ? <ListLoading rows={2} label="Loading your old rule cards" />
        : lib.isError && !lib.data ? <StateCard icon="warn" tone="amber" title="Couldn't load your old rule cards and stock lists" action={<Btn label="Try again" onPress={() => { void lib.refetch(); }} />}>{`${NAME} keeps trading.`}</StateCard>
        : cards.length > 0 && <><SectionHead count={String(cards.length)}>My old rule cards</SectionHead>
          <ListCard label="My old rule cards">{cards.map((r) => { const v = ruleRow(r); return (
            <ListRow key={r.id} to={ruleHref(r.id)} icon={VIEW_ICON[v.icon]} tone={v.tone} title={v.title} sub={v.sub}
              extra={<View style={{ justifyContent: "center", paddingRight: t.space[3] }}><Button small label="Use" accessibilityLabel={`Use ${r.name} for a new rule`} onPress={() => go(asNewRule(r.id))} style={{ paddingHorizontal: t.space[4] }} /></View>} />); })}</ListCard></>}

      {!q.isPending && !lib.isPending && !(lib.isError && !lib.data) && <><SectionHead count={lists.length ? String(lists.length) : undefined}>My stock lists</SectionHead>
      <ListCard label="My stock lists">
        {lists.map((l) => <ListRow key={l.id} to={listHref(l.name)} title={l.name} sub={`${l.size} stock${l.size === 1 ? "" : "s"}`} />)}
        {!lists.length && <ListRow to={`${LISTS}?new=1`} title="Make a list" sub="Your own stocks, for any rule" />}
      </ListCard></>}
      </>}

      <ConfirmSheet open={ask} onClose={() => setAsk(false)} title={`Delete ${drop?.name ?? "this unfinished rule"}?`} kind="danger" confirm="Delete it" cancel="Keep it" onConfirm={() => { if (drop) dropDraft(drop.key); setAsk(false); }}>
        <T>It was never saved, so it cannot be brought back.</T>
      </ConfirmSheet>
    </Screen>
  );
}
