// R3, the Rules library (decision 25; #1341; audit5 6.7): the live rule's card first, then paper experiments, tested
// rules, drafts and retired ones; the test budget always visible with its (i); one primary action, "New rule".
// Until the storage functions are in the database (lane builder-store) the page lists the drafts kept on this device
// and says so; no budget figure is invented.
import { useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { experimentsOf, Whole } from "../components/Experiment";
import { Sheet } from "../components/Sheet";
import { experimentView, findExperiment } from "../lib/experiment";
import { library } from "../lib/rulesApi";
import { BUDGET_WHY, GROUPS, budgetLine, groupOf, stateLine, type Group, type StoredRule } from "../lib/rules";
import { dateWord } from "../lib/fmt";
import { TEMPLATES_NOTE, TemplateCards } from "../components/RuleTemplates";
import { LIVE_TEMPLATE } from "../lib/ruleTemplates";
import { NAME } from "../brand/brand";
import "./rule.css";
import "./rules.css";

// R9 (#1457): the drafter's sheet loads only when opened
const DescribeIdea = lazy(() => import("../components/DescribeIdea"));

export const RULES = "/rule/rules";
export const ruleHref = (id: string) => `${RULES}/${encodeURIComponent(id)}`;

const EMPTY: Record<Group, string> = {
  live: "", experiments: "",
  tested: "No tested rules yet. A rule is tested once you freeze it.",
  drafts: "No drafts yet. A draft costs nothing until you test it.",
  retired: "",
};

export function Rules() {
  const { overview } = useRunCtx();
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const exp = findExperiment("trend_momentum", experimentsOf(overview?.heartbeat));
  const [why, setWhy] = useState(false);
  const [describe, setDescribe] = useState(false);
  const nav = useNavigate();
  const budget = lib.data?.budget ?? null;
  return (
    <>
      <p className="rules-back"><Link to="/rule">‹ Rule</Link></p>
      <div className="rules-head">
        <h1 className="page-title">Rules</h1>
        <span className="rules-head-acts">
          <button type="button" className="rules-btn rules-describe-btn" aria-haspopup="dialog" onClick={() => setDescribe(true)}>Describe an idea</button>
          <Link to={`${RULES}/new`} className="btn rules-btn primary rules-new">New rule</Link>
        </span>
      </div>
      <p className="rules-budget">
        <span className="num" role="status">{lib.isPending ? "Tests left this month: …" : budgetLine(budget)}</span>
        <button type="button" className="rules-i" aria-label="Why tests are limited" aria-haspopup="dialog" onClick={() => setWhy(true)}>i</button>
        {budget && budget.left <= 0 && budget.resetsOn && <span className="muted"> · next test available on {dateWord(budget.resetsOn)}</span>}
      </p>
      {lib.data && !lib.data.storage && (
        <p className="banner rules-banner">Rule storage is not ready yet. Drafts are kept on this device only, and no test can start until it is.</p>
      )}
      {lib.isError && <p className="banner rules-banner" role="alert">Couldn't load your rules. {NAME} keeps trading.{" "}
        <button type="button" className="linkbtn" onClick={() => { void lib.refetch(); }}>Try again</button></p>}

      <section aria-labelledby="live-h" className="rules-group">
        <h2 id="live-h" className="section-h">Running on paper</h2>
        <ul className="rows">
          <li><Link to="/rule" className="row">
            <span className="row-mid"><b>Trend momentum</b>
              <span className="muted"><Whole text={exp ? experimentView(exp).text : "Experiment · paper only"} /></span></span>
            <span className="row-end" aria-hidden="true">›</span>
          </Link></li>
        </ul>
        {/* C7-2 (#1611): the rule that trades today, copied into a draft (the closest the rule card can write it) */}
        <p className="rules-live-acts"><button type="button" className="rules-btn" onClick={() => nav(`${RULES}/new`, { state: { template: LIVE_TEMPLATE.id } })}>
          Copy into a draft</button></p>
      </section>

      <section aria-labelledby="start-h" className="rules-group">
        <h2 id="start-h" className="section-h">Start from</h2>
        <p className="muted rules-starters-note">{TEMPLATES_NOTE}</p>
        <TemplateCards onPick={(t) => nav(`${RULES}/new`, { state: { template: t.id } })} />
      </section>

      {lib.isPending ? <span className="sk sk-card" role="status" aria-label="Loading your rules" /> : GROUPS.map((g) => {
        const rows = (lib.data?.rules ?? []).filter((r) => groupOf(r.state) === g.id);
        const extra = g.id === "retired" ? [{ id: "day", title: "Dip rule · SPY late-day rule", line: "The retired day rules · do not affect trading", to: "/rule#retired" }] : [];
        if (!rows.length && !extra.length && !EMPTY[g.id]) return null;
        return (
          <section key={g.id} aria-labelledby={`g-${g.id}`} className="rules-group">
            <h2 id={`g-${g.id}`} className="section-h">{g.title}</h2>
            {rows.length || extra.length ? (
              <ul className="rows">
                {rows.map((r) => <RuleRow key={r.id} r={r} />)}
                {extra.map((x) => (
                  <li key={x.id}><Link to={x.to} className="row"><span className="row-mid"><b>{x.title}</b><span className="muted">{x.line}</span></span>
                    <span className="row-end" aria-hidden="true">›</span></Link></li>
                ))}
              </ul>
            ) : <p className="muted rules-empty">{EMPTY[g.id]}</p>}
          </section>
        );
      })}

      {describe && (
        <Suspense fallback={null}>
          <DescribeIdea open={describe} onClose={() => setDescribe(false)} lists={lib.data?.lists ?? []}
            onDraft={(draft) => nav(`${RULES}/new`, { state: { draft } })} />
        </Suspense>
      )}
      <Sheet open={why} onClose={() => setWhy(false)} title="Why tests are limited">
        {BUDGET_WHY.map((s) => <p key={s} style={{ marginTop: 0 }}>{s}</p>)}
        <p className="muted" style={{ marginBottom: 0 }}>The count starts again on the 1st of each month.</p>
      </Sheet>
    </>
  );
}

function RuleRow({ r }: { r: StoredRule }) {
  return (
    <li><Link to={ruleHref(r.id)} className="row">
      <span className="row-mid"><b>{r.name}</b><span className="muted">{stateLine(r)}</span></span>
      <span className="row-end" aria-hidden="true">›</span>
    </Link></li>
  );
}
