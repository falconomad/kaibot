// R3, the Rules library (decision 25; #1341; audit5 6.7; clean-up of 22 Dec 2026, cleanup.md 4): what runs today first, then
// what can be started (New rule, Describe an idea, the tests left), the rule's way in three marks on the first visit, the
// examples and the owner's rules, each as one row (lib/rulesview.ts). A shortened text opens in full in its sheet.
// Until the storage functions are in the database (lane builder-store) the page lists the drafts kept on this device
// and says so; no budget figure is invented.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, lazy, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { experimentsOf } from "../components/Experiment";
import { ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../components/Cards";
import { PathMarks } from "../components/PathMarks";
import { Sheet } from "../components/Sheet";
import { RulesHead } from "../components/RulesHead";
import { experimentView, findExperiment } from "../lib/experiment";
import { library, retire, saveDraft } from "../lib/rulesApi";
import { BUDGET_WHY, GROUPS, copyName, discarded, groupOfRule, type Group, type StoredRule } from "../lib/rules";
import { TEMPLATES_NOTE } from "../components/RuleTemplates";
import { LIVE_TEMPLATE, TEMPLATES, templateLine, type Template } from "../lib/ruleTemplates";
import { NAME } from "../brand/brand";
import { ROAD_CARDS, roadSeen, setRoadSeen } from "../lib/ruletrack";
import { PATH, VIEW_ICON, exampleRow, ruleRow, testsLeft } from "../lib/rulesview";
import { said } from "../lib/writes";
import "./rule.css";
import "./rules.css";
import "./ruleview.css";

export const RULES = "/rule/rules";
export const ruleHref = (id: string) => `${RULES}/${encodeURIComponent(id)}`;
// R9 (#1457): the drafter's sheet loads only when opened
const DescribeIdea = lazy(() => import("../components/DescribeIdea"));

const EMPTY: Record<Group, string> = {
  live: "", experiments: "",
  tested: "No tested rules yet. A rule is tested once you lock it.",
  drafts: "No drafts yet. A draft costs nothing until you test it.",
  retired: "",
};

export function Rules() {
  const { overview } = useRunCtx();
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const exp = findExperiment("trend_momentum", experimentsOf(overview?.heartbeat));
  const [sheet, setSheet] = useState<"why" | "path" | "describe" | null>(null);
  const [example, setExample] = useState<Template | null>(null);
  const nav = useNavigate();
  const gone = (useLocation().state as { discarded?: string } | null)?.discarded ?? null;
  const [road, setRoad] = useState(() => !roadSeen());
  const tests = testsLeft(lib.data?.budget ?? null);
  const start = (t: Template) => nav(`${RULES}/new`, { state: { template: t.id } });
  const close = () => setSheet(null);
  return (
    <>
      <RulesHead at="rules" />
      {gone && <p className="banner rules-banner" role="status">Discarded the draft “{gone}”.</p>}

      <ListCard label="Current rule">
        <ListRow to="/rule" title={<span className="rv-now"><small>Running on paper</small>Trend momentum</span>} sub={exp ? experimentView(exp).text : "Experiment · paper only"}
          lead={<span className="lc-chip big tn-violet" aria-hidden="true"><svg className="lc-ic" width="27" height="27" viewBox="0 0 24 24"><path d={VIEW_ICON.trend} /></svg></span>} />
        {/* C7-2 (#1611): the rule that trades today, copied into a draft (the closest the rule card can write it) */}
        <li><button type="button" className="lc-row rv-copy" onClick={() => start(LIVE_TEMPLATE)}><svg className="lc-ic" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d={VIEW_ICON.doc} /></svg><span className="lc-words">Copy into a draft</span><svg className="lc-ic lc-chev" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg></button></li>
      </ListCard>

      <Link to={`${RULES}/new`} className="btn rules-btn primary rv-main"><span aria-hidden="true">+</span>New rule</Link>
      <ListCard label="Start a rule">
        <ListRow icon={VIEW_ICON.spark} tone="cyan" title="Describe an idea" sub={`Say it in a sentence; ${NAME} fills in the fields`} onPress={() => setSheet("describe")} />
        <ListRow icon={VIEW_ICON.flask} tone="blue" title={<span role="status">{lib.isPending ? "Tests left this month: …" : tests.title}</span>} sub={lib.isPending ? undefined : tests.sub}
          end={tests.dots.length > 0 && <span className="rv-dots" aria-hidden="true">{tests.dots.map((on, i) => <i key={i} className={on ? "on" : undefined} />)}</span>}
          extra={<button type="button" className="rv-info" aria-label="Why tests are limited" aria-haspopup="dialog" onClick={() => setSheet("why")}><svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={VIEW_ICON.info} /></svg></button>} />
      </ListCard>
      {lib.data && !lib.data.storage && <p className="banner rules-banner">Rule storage is not ready yet. Drafts are kept on this device only, and no test can start until it is.</p>}

      {road && <>
        <SectionHead action={{ label: "Got it", onPress: () => { setRoadSeen(); setRoad(false); } }}>How a rule goes</SectionHead>
        <PathMarks marks={PATH} label="How a rule goes" onPress={() => setSheet("path")} /></>}

      <SectionHead count="not tested for you">Start from an example</SectionHead>
      <ListCard label="Examples to start from">
        {TEMPLATES.map((t) => { const r = exampleRow(t); return <ListRow key={t.id} icon={VIEW_ICON[r.icon]} tone={r.tone} title={r.title} sub={r.sub} onPress={() => setExample(t)} />; })}
      </ListCard>

      {lib.isPending ? <ListLoading rows={3} label="Loading your rules" />
        : lib.isError && !lib.data ? <StateCard icon="warn" tone="amber" title="Couldn't load your rules" action={<button type="button" onClick={() => { void lib.refetch(); }}>Try again</button>}>{NAME} keeps trading.</StateCard>
        : GROUPS.map((g) => {
          // C7-11: a deleted draft is retired on the server but was never frozen: it is not listed at all
          const rows = (lib.data?.rules ?? []).filter((r) => !discarded(r) && groupOfRule(r) === g.id);
          if (!rows.length && !EMPTY[g.id]) return null;
          return (
            <section key={g.id} aria-labelledby={`g-${g.id}`} className="rv-group">
              <SectionHead id={`g-${g.id}`} count={rows.length || undefined}>{g.title}</SectionHead>
              {rows.length ? <ListCard label={g.title}>{rows.map((r) => <RuleRow key={r.id} r={r} />)}</ListCard> : <p className="muted rules-empty">{EMPTY[g.id]}</p>}
            </section>
          );
        })}

      <Sheet open={sheet === "why"} onClose={close} title="Why tests are limited">
        {BUDGET_WHY.map((s) => <p key={s} style={{ marginTop: 0 }}>{s}</p>)}
        <p className="muted" style={{ marginBottom: 0 }}>The count starts again on the 1st of each month.</p>
      </Sheet>
      <Sheet open={sheet === "path"} onClose={close} title="How a rule goes">
        <ol className="rv-road">{ROAD_CARDS.map((c) => <li key={c.title}><b>{c.title}</b><span className="muted">{c.text}</span></li>)}</ol>
      </Sheet>
      <Sheet open={example !== null} onClose={() => setExample(null)} title={example?.title ?? ""}>
        {example && <>
          <p style={{ marginTop: 0 }}>{example.idea}</p>
          <p>{templateLine(example)}</p>
          {example.note && <p className="muted">{example.note}</p>}
          <p className="muted rules-note">{TEMPLATES_NOTE}</p>
          <button type="button" className="primary rules-cta" onClick={() => start(example)}>Start from this</button></>}
      </Sheet>
      {sheet === "describe" && (
        <Suspense fallback={null}>
          <DescribeIdea open onClose={close} lists={lib.data?.lists ?? []} onDraft={(draft) => nav(`${RULES}/new`, { state: { draft } })} />
        </Suspense>
      )}
    </>
  );
}

function RuleRow({ r }: { r: StoredRule }) {
  const [menu, setMenu] = useState(false);
  const v = ruleRow(r);
  return <ListRow to={ruleHref(r.id)} icon={VIEW_ICON[v.icon]} tone={v.tone} title={v.title} sub={v.sub} extra={r.state === "draft" && <>
    <button type="button" className="rules-rowmore" aria-label={`More for “${r.name}”`} aria-haspopup="dialog" onClick={() => setMenu(true)}>…</button>
    <DraftMenu r={r} open={menu} onClose={() => setMenu(false)} /></>} />;
}

/** C7-11 (#1676): a draft can be duplicated (to try a variant) or deleted (with a confirm). Deleting retires it on the
 *  server, as 0073 does for drafts; a draft costs nothing, so no test is involved either way. */
function DraftMenu({ r, open, onClose }: { r: StoredRule; open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [ask, setAsk] = useState(false);
  const done = () => { void qc.invalidateQueries({ queryKey: ["rules"] }); };
  const dup = useMutation({ mutationFn: () => saveDraft(null, copyName(r.name), r.fields, r.why),
    onSuccess: (s) => { done(); onClose(); nav(ruleHref(s.id)); } });
  const del = useMutation({ mutationFn: () => retire(r.id), onSuccess: (ok) => { if (ok) { done(); onClose(); } } });
  return (
    <Sheet open={open} onClose={() => { setAsk(false); onClose(); }} title={r.name}>
      {!ask ? (
        <div className="rules-menu">
          <button type="button" disabled={dup.isPending} onClick={() => dup.mutate()}>{dup.isPending ? "Duplicating…" : "Duplicate as a new draft"}</button>
          <button type="button" className="danger" onClick={() => setAsk(true)}>Delete draft…</button>
        </div>
      ) : (
        <div className="rules-menu" role="alertdialog" aria-label="Delete this draft">
          <p style={{ margin: 0 }}>Delete “{r.name}”? It was never tested, so no test is given back or used.</p>
          <button type="button" onClick={() => setAsk(false)}>Keep it</button>
          <button type="button" className="danger" disabled={del.isPending} onClick={() => del.mutate()}>{del.isPending ? "Deleting…" : "Delete the draft"}</button>
        </div>
      )}
      {del.data === false && <p className="muted" role="status">Deleting needs the rule storage, which is not ready yet.</p>}
      {(dup.isError || del.isError) && <p className="loss" role="alert">{said(dup.error ?? del.error, `Not done: ${String(((dup.error ?? del.error) as Error)?.message ?? "")}. Try again.`)}</p>}
    </Sheet>
  );
}
