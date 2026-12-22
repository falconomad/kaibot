// R3, the Rules library (decision 25; #1341; audit5 6.7): the live rule's card first, then paper experiments, tested
// rules, drafts and retired ones; the test budget always visible with its (i); one primary action, "New rule".
// Page map v6 (#1600): this is the Rules tab's first page; its head (components/RulesHead.tsx) holds New rule, Describe
// an idea and the Rules · Lists segments.
// Until the storage functions are in the database (lane builder-store) the page lists the drafts kept on this device
// and says so; no budget figure is invented.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { experimentsOf, Whole } from "../components/Experiment";
import { Sheet } from "../components/Sheet";
import { RulesHead } from "../components/RulesHead";
import { experimentView, findExperiment } from "../lib/experiment";
import { library, retire, saveDraft } from "../lib/rulesApi";
import { BUDGET_WHY, GROUPS, budgetLine, copyName, discarded, groupOfRule, stateLine, type Group, type StoredRule } from "../lib/rules";
import { TEMPLATES_NOTE, TemplateCards } from "../components/RuleTemplates";
import { LIVE_TEMPLATE } from "../lib/ruleTemplates";
import { NAME } from "../brand/brand";
import { ROAD_CARDS, roadSeen, setRoadSeen, trackChip } from "../lib/ruletrack";
import "./rule.css";
import "./rules.css";
import { said } from "../lib/writes";

export const RULES = "/rule/rules";
export const ruleHref = (id: string) => `${RULES}/${encodeURIComponent(id)}`;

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
  const [why, setWhy] = useState(false);
  const nav = useNavigate();
  const gone = (useLocation().state as { discarded?: string } | null)?.discarded ?? null;
  const budget = lib.data?.budget ?? null;
  const [road, setRoad] = useState(() => !roadSeen());
  return (
    <>
      <RulesHead at="rules" />
      {gone && <p className="banner rules-banner" role="status">Discarded the draft “{gone}”.</p>}
      {road && <RoadCards onDone={() => { setRoadSeen(); setRoad(false); }} />}
      <p className="rules-budget">
        <span className="num" role="status">{lib.isPending ? "Tests left this month: …" : budgetLine(budget)}</span>
        <button type="button" className="rules-i" aria-label="Why tests are limited" aria-haspopup="dialog" onClick={() => setWhy(true)}>i</button>
      </p>
      {lib.data && !lib.data.storage && (
        <p className="banner rules-banner">Rule storage is not ready yet. Drafts are kept on this device only, and no test can start until it is.</p>
      )}
      {lib.isError && <p className="banner rules-banner" role="alert">Couldn't load your rules. {NAME} keeps trading.{" "}
        <button type="button" className="linkbtn" onClick={() => { void lib.refetch(); }}>Try again</button></p>}

      <section aria-labelledby="live-h" className="rules-group">
        <h2 id="live-h" className="section-h">Current rule · running on paper</h2>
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
        // C7-11: a deleted draft is retired on the server but was never frozen: it is not listed at all
        const rows = (lib.data?.rules ?? []).filter((r) => !discarded(r) && groupOfRule(r) === g.id);
        if (!rows.length && !EMPTY[g.id]) return null;
        return (
          <section key={g.id} aria-labelledby={`g-${g.id}`} className="rules-group">
            <h2 id={`g-${g.id}`} className="section-h">{g.title}</h2>
            {rows.length ? (
              <ul className="rows">
                {rows.map((r) => <RuleRow key={r.id} r={r} />)}
              </ul>
            ) : <p className="muted rules-empty">{EMPTY[g.id]}</p>}
          </section>
        );
      })}

      <Sheet open={why} onClose={() => setWhy(false)} title="Why tests are limited">
        {BUDGET_WHY.map((s) => <p key={s} style={{ marginTop: 0 }}>{s}</p>)}
        <p className="muted" style={{ marginBottom: 0 }}>The count starts again on the 1st of each month.</p>
      </Sheet>
    </>
  );
}

/** C7-4 (#1613): on the first visit the rule's road as three short cards, with why a test is "spent". Kept away once
 *  read (this device). */
function RoadCards({ onDone }: { onDone: () => void }) {
  return (
    <section aria-labelledby="road-h" className="rules-group rules-road">
      <h2 id="road-h" className="section-h">How a rule goes</h2>
      <ol className="rules-road-cards">
        {ROAD_CARDS.map((c, i) => (
          <li key={c.title} className="card"><span className="rules-n" aria-hidden="true">{i + 1}</span>
            <b>{c.title}</b><span className="muted">{c.text}</span></li>
        ))}
      </ol>
      <p className="rules-live-acts"><button type="button" className="rules-btn" onClick={onDone}>Got it</button></p>
    </section>
  );
}

function RuleRow({ r }: { r: StoredRule }) {
  const [menu, setMenu] = useState(false);
  return (
    <li className={r.state === "draft" ? "rules-rowwrap" : undefined}><Link to={ruleHref(r.id)} className="row">
      <span className="row-mid"><b>{r.name}</b><span className="muted">{stateLine(r)}</span>
        <span className={`tag rules-stage${r.state === "retired" ? " retired" : ""}`}>{trackChip(r.state)}</span></span>
      <span className="row-end" aria-hidden="true">›</span>
    </Link>
    {r.state === "draft" && <>
      <button type="button" className="rules-rowmore" aria-label={`More for “${r.name}”`} aria-haspopup="dialog" onClick={() => setMenu(true)}>…</button>
      <DraftMenu r={r} open={menu} onClose={() => setMenu(false)} />
    </>}
    </li>
  );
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
