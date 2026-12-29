// The Rules page (owner-approved designs of 23 Dec 2026, the single rule builder): what runs today, New rule, the owner's own
// rules with the unfinished ones first, the old rule cards (decision 25), which open as before and can be used as the start
// of a new rule, and the stock lists. The builder itself is its own chunk (profiles/builder).
import { BARS } from "../components/Extended";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { experimentsOf } from "../components/Experiment";
import { ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../components/Cards";
import { RulesHead } from "../components/RulesHead";
import { Sheet } from "../components/Sheet";
import { engineDetail, findExperiment, multiDayFrom, noneActive } from "../lib/experiment";
import { experimentView } from "../lib/experimentwords";
import { library } from "../lib/rulesApi";
import { discarded } from "../lib/rules";
import { NAME } from "../brand/brand";
import { type RulesShape, useRulesShape } from "../lib/rulesshape";
import { runOver } from "../lib/endline";
import { OWN_RULE, REPLAY_TAG, VIEW_ICON, currentRule, ownRuleNow, ruleRow } from "../lib/rulesview";
import { useRunProfile } from "../profiles/runs";
import { useProfileList } from "../profiles/useProfileList";
import { dropDraft, editKey, useDrafts, type Draft } from "../profiles/builder/drafts";
import { RULES_HOME, asNewRule, goOn, savedPath as own } from "../profiles/builder/paths";
import { MAIN_RUN, notFinished } from "../profiles/builder/words";
import "./rule.css";
import "./rules.css";
import "./ruleview.css";

export const RULES = RULES_HOME;
export const ruleHref = (id: string) => `${RULES}/${encodeURIComponent(id)}`;
export function Rules() {
  const { run, overview } = useRunCtx();
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const { list, besides, q } = useProfileList();
  const kept = useDrafts();
  const exp = findExperiment("trend_momentum", experimentsOf(overview?.heartbeat));
  const nav = useNavigate();
  const gone = (useLocation().state as { discarded?: string } | null)?.discarded ?? null;
  const [drop, setDrop] = useState<Draft | null>(null);
  const mine = list.filter((p) => p.kind === "custom"), live = mine.find((p) => p.active_run_id !== null), fresh = kept.filter((d) => d.id === null);
  const rp = useRunProfile(run.id, run.kind === "paper"), over = runOver(overview, live?.active_run_id ?? null);
  const now = currentRule(run, live, rp.data, run.kind === "paper" && runOver(overview, run.id), over, noneActive(multiDayFrom(engineDetail(overview?.heartbeat))));
  const cards = (lib.data?.rules ?? []).filter((r) => !discarded(r)), lists = lib.data?.lists ?? [];
  const shape = useRulesShape(q.isPending || lib.isPending ? null : [mine.length + fresh.length, cards.length, lists.length || 1]);
  return (
    <>
      <RulesHead at="rules" />
      {gone && <p className="banner rules-banner" role="status">Discarded the draft “{gone}”.</p>}

      <div className="rh-top">
        <ListCard label="Current rule">
          <ListRow to={live ? own(live.id) : "/rule"} title={<span className="rv-now"><small>{now.word}</small>{q.isPending || (now.name === null && rp.isPending) ? <span className="sk sk-t">{MAIN_RUN}</span> : now.name ?? MAIN_RUN}</span>} sub={live ? `Version ${live.version}` : now.own ? OWN_RULE.tag : run.kind !== "paper" ? REPLAY_TAG : exp ? experimentView(exp).text : "Paper only"}
            lead={<span className="lc-chip big tn-violet" aria-hidden="true"><svg className="lc-ic" width="27" height="27" viewBox="0 0 24 24"><path d={VIEW_ICON.trend} /></svg></span>} />
        </ListCard>
        <Link to={`${RULES}/new`} className="btn rules-btn primary rv-main"><svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5 V19 M5 12 H19" /></svg>New rule</Link>
      </div>

      {shape ? <Shape rows={shape} /> : <>
      <section aria-labelledby="g-own" className="rv-group">
        <SectionHead id="g-own" count={mine.length + fresh.length || undefined}>My rules</SectionHead>
        {q.isPending ? <ListLoading rows={2} label="Loading your rules" />
          : q.isError && !q.data && !fresh.length ? <StateCard icon="warn" tone="amber" title="Couldn't load your rules" action={<button type="button" onClick={() => { void q.refetch(); }}>Try again</button>}>{NAME} keeps trading.</StateCard>
          : !mine.length && !fresh.length ? <p className="muted rules-empty">{NO_RULES}</p>
          : <ListCard label="My rules">
            {fresh.map((d) => <ListRow key={d.key} icon={VIEW_ICON.pen} tone="blue" title={d.name ?? "Unnamed rule"} sub={notFinished(d.seen)} to={goOn(d)} end={<span className="rh-go">Go on</span>}
              extra={<button type="button" className="rules-rowmore" aria-label={`More for ${d.name ?? "the unnamed rule"}`} aria-haspopup="dialog" onClick={() => setDrop(d)}>…</button>} />)}
            {mine.map((p) => { const side = besides(p.id), edit = kept.some((d) => d.key === editKey(p.id) && d.base === p.version); return (
              <ListRow key={p.id} icon={VIEW_ICON.trend} tone="violet" title={p.name} to={own(p.id)}
                sub={`${ownRuleNow(p.active_run_id !== null, side, over)} · version ${p.version}${edit ? " · changes not saved" : ""}`} />); })}
          </ListCard>}
      </section>

      {/* after useRulesShape's wait each group still comes after the ones above it */}
      {q.isPending ? null : lib.isPending ? <ListLoading rows={2} label="Loading your old rule cards" />
        : lib.isError && !lib.data ? <StateCard icon="warn" tone="amber" title="Couldn't load your old rule cards and stock lists" action={<button type="button" onClick={() => { void lib.refetch(); }}>Try again</button>}>{NAME} keeps trading.</StateCard>
        : cards.length > 0 && <section aria-labelledby="g-old" className="rv-group">
          <SectionHead id="g-old" count={cards.length}>My old rule cards</SectionHead>
          <ListCard label="My old rule cards">{cards.map((r) => { const v = ruleRow(r); return (
            <ListRow key={r.id} to={ruleHref(r.id)} icon={VIEW_ICON[v.icon]} tone={v.tone} title={v.title} sub={v.sub}
              extra={<button type="button" className="btn rh-use" aria-label={`Use ${r.name} for a new rule`} onClick={() => nav(asNewRule(r.id))}>Use</button>} />); })}</ListCard>
        </section>}

      {!q.isPending && !lib.isPending && !(lib.isError && !lib.data) && <section aria-labelledby="g-lists" className="rv-group">
        <SectionHead id="g-lists" count={lists.length || undefined}>My stock lists</SectionHead>
        <ListCard label="My stock lists">
          {lists.map((l) => <ListRow key={l.id} to={`/rule/lists?list=${encodeURIComponent(l.name)}`} title={l.name} sub={`${l.size} stock${l.size === 1 ? "" : "s"}`} />)}
          {!lists.length && <ListRow to="/rule/lists?new=1" title="Make a list" sub="Your own stocks, for any rule" />}
        </ListCard>
      </section>}
      </>}

      <Sheet open={drop !== null} onClose={() => setDrop(null)} title={`Delete ${drop?.name ?? "this unfinished rule"}?`}>
        <p style={{ marginTop: 0 }}>It was never saved, so it cannot be brought back.</p>
        <div className="rules-menu"><button type="button" onClick={() => setDrop(null)}>Keep it</button><button type="button" className="danger" onClick={() => { if (drop) dropDraft(drop.key); setDrop(null); }}>Delete it</button></div>
      </Sheet>
    </>
  );
}

const NO_RULES = "None yet. New rule takes you through it in 12 short steps, each already filled in.";
/** The page's groups in grey, as long as the last time (lib/rulesshape.ts). */
const Shape = ({ rows: [mine, cards, lists] }: { rows: RulesShape }) => <div className="rv-shape" role="status" aria-busy="true" aria-label="Loading your rules">
  <div className="rv-group"><SectionHead>My rules</SectionHead>{mine ? <ListLoading rows={mine} label="" /> : <p className="muted rules-empty" data-ghost={NO_RULES}>{BARS}</p>}</div>
  {cards > 0 && <div className="rv-group"><SectionHead>My old rule cards</SectionHead><ListLoading rows={cards} label="" /></div>}
  <div className="rv-group"><SectionHead>My stock lists</SectionHead><ListLoading rows={lists} label="" /></div>
</div>;
