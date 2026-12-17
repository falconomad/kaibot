// R6 Test result (#1342; audit5 6.7): the verdict sentence first, in words; four tiles, never more; always against the
// same amount in SPY at the rule's own invested share; no table of variants, no sort by return, no "improve" hint;
// the idea count in the header. States: queued (the runner starts after the 16 Dec release), being tested, could not
// run (what is missing), did not pass, passed on its own, paper experiment, retired.
// Also the screen a draft or a frozen rule opens on (RuleScreen), and R7 / R8 behind their own addresses: they are
// not linked from the menu until the engine runner exists.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { getRule, retire, saveDraft } from "../lib/rulesApi";
import { rulesRpc } from "../lib/rulesRpc";
import {
  NOT_YET, copyName, editable, experimentLine, factsLine, mayExperiment, readBack, tiles, verdict, whyNoExperiment, type StoredRule,
} from "../lib/rules";
import { dateWord } from "../lib/fmt";
import { NAME } from "../brand/brand";
import { RuleBuilder } from "./RuleBuilder";
import { isDraft, type Draft } from "../lib/ruleDraft";
import { templateOf } from "../lib/ruleTemplates";
import { RULES, ruleHref } from "./Rules";
import { ResultChart } from "../components/ResultChart";
import { RuleTrack } from "../components/RuleTrack";
import "./rule.css";
import "./rules.css";

/** /rule/rules/new and /rule/rules/:id: the builder for a draft, the result for a frozen rule. */
export function RuleScreen() {
  const { id } = useParams();
  const st = useLocation().state as { born?: boolean; draft?: Draft; template?: string } | null;
  const born = st?.born === true;
  // R9: a draft from "Describe an idea" on R3 arrives in the address's state and fills the new rule once
  const draft = isDraft(st?.draft) ? st.draft : null;
  // C7-2 (#1611): an example from "Start from" on R3 fills the new rule the same way, each field marked suggested
  const template = draft ? null : templateOf(st?.template);
  const isNew = !id || id === "new";
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id!), enabled: !isNew, staleTime: 30_000 });
  if (isNew) return <RuleBuilder key="new" rule={null} draft={draft} template={template} />;
  if (q.isPending) return <span className="sk sk-card" role="status" aria-label="Loading the rule" />;
  if (q.isError) return <p className="banner" role="alert">Couldn't load this rule. {NAME} keeps trading.{" "}
    <button type="button" className="linkbtn" onClick={() => { void q.refetch(); }}>Try again</button></p>;
  if (!q.data) return <NotFound />;
  return editable(q.data) ? <RuleBuilder key={born ? "new" : q.data.id} rule={q.data} /> : <RuleResult rule={q.data} />;
}

function NotFound() {
  return (<>
    <p className="rules-back"><Link to={RULES}>‹ Rules</Link></p>
    <h1 className="page-title">Rule not found</h1>
    <p className="muted">This rule is not saved here. Rules kept on another device before the rule storage was ready stay on that device.</p>
  </>);
}

export function RuleResult({ rule: r }: { rule: StoredRule }) {
  const v = verdict(r);
  const res = r.result;
  // 0073 retires only drafts and tested rules; a frozen rule (queued, testing, could not run) waits for its result
  const inTest = ["queued", "testing", "could_not_run"].includes(r.state);
  const hasResult = ["did_not_pass", "passed", "experiment", "retired"].includes(r.state) && !!res;
  const qc = useQueryClient();
  const nav = useNavigate();
  const [ask, setAsk] = useState(false);
  const retireIt = useMutation({ mutationFn: () => retire(r.id), onSuccess: () => {
    void qc.invalidateQueries({ queryKey: ["rules"] }); void qc.invalidateQueries({ queryKey: ["rule", r.id] }); setAsk(false); } });
  const copy = useMutation({ mutationFn: () => saveDraft(null, copyName(r.name), r.fields, r.why), onSuccess: (s) => {
    void qc.invalidateQueries({ queryKey: ["rules"] }); nav(ruleHref(s.id)); } });
  const tested = r.result?.testedOn ?? null;
  const head = [tested ? `Tested ${dateWord(tested)}` : r.frozenAt ? `Frozen ${dateWord(r.frozenAt)}` : "Frozen",
    tested ? "frozen" : null, r.ideaNo ? `idea ${r.ideaNo} of yours` : null].filter(Boolean).join(" · ");
  const facts = factsLine(res);
  return (
    <>
      <p className="rules-back"><Link to={RULES}>‹ Rules</Link></p>
      <div className="rules-reshead">
        <h1 className="page-title">{r.name}</h1>
        <p className="muted num" style={{ margin: 0 }}>{head}</p>
      </div>
      <RuleTrack state={r.state} />
      <div className="rules-result">
      <section className={`card rules-verdict ${r.state}`} aria-labelledby="vd-h">
        <h2 id="vd-h">{v.head}</h2>
        <p style={{ margin: 0 }}>{v.body}</p>
        {/* #1702 (verdict rules 2): a hand-picked list is exploratory only, and why a rule cannot pass, in words */}
        {r.exploratoryOnly && r.fields.universe === "list" && <p className="rules-explo"><span className="tag">Exploratory only</span>
          {" "}A rule on a hand-picked list cannot pass: the list was chosen today, with hindsight. Its test shows what happened, nothing more.</p>}
        {(r.cannotPassBecause?.length ?? 0) > 0 && <div className="rules-cannot"><p className="rules-label">Why it cannot pass</p>
          <ul>{r.cannotPassBecause!.map((w) => <li key={w}>{w}</li>)}</ul></div>}
        {res?.ideaProgramme && r.ideaNo && <p className="muted" style={{ marginBottom: 0 }}>This is idea {r.ideaNo} of yours and {res.ideaProgramme} of the programme
          {res.passMark ? `; the pass mark for luck is now ${res.passMark}` : ""}. Every test raises the pass mark.</p>}
      </section>

      {hasResult && <>
        <ul className="rules-tilerow" aria-label="The test in four figures">
          {tiles(res).map((t) => (
            <li key={t.label} className="card rules-figure"><span className="rules-label">{t.label}</span>
              <b className="num">{t.value}</b><span className="muted">{t.note}</span></li>
          ))}
        </ul>
        <section className="card" aria-labelledby="ch-h">
          <h2 id="ch-h">The rule against the same amount in SPY</h2>
          {res && res.series.length > 1 ? <ResultChart series={res.series} unseenFrom={res.keptUnseenFrom} frozenOn={r.frozenAt} /> : <p className="muted" style={{ margin: 0 }}>The chart is {NOT_YET}.</p>}
          {facts && <p className="muted num" style={{ marginBottom: 0 }}>{facts}</p>}
        </section>
        <section className="card" aria-labelledby="ku-h">
          <h2 id="ku-h">Kept unseen</h2>
          <p style={{ marginTop: 0 }}>{res?.keptUnseenFrom ? `Prices from ${dateWord(res.keptUnseenFrom)} on were kept unseen by this test.` : `How much was kept unseen is ${NOT_YET}.`}
            {" "}{res?.finalCheckUsed ? "The one final check on them was used." : "One final check on them is possible, once."}</p>
          {!res?.finalCheckUsed && <><button type="button" disabled aria-describedby="fc-why">Ask for the final check…</button>
            <p id="fc-why" className="muted rules-note">The final check needs the test runner, which starts after {dateWord("2026-12-16")}.</p></>}
        </section>
      </>}

      <section className="card" aria-labelledby="rd-h">
        <h2 id="rd-h">The rule, as frozen</h2>
        <dl className="rule-lines">{(r.readback ?? readBack(r.fields)).map((l) => <div key={l.label}><dt>{l.label}</dt><dd>{l.text}</dd></div>)}</dl>
        {r.why && <p className="muted" style={{ marginBottom: 0 }}><b>The idea:</b> “{r.why}”</p>}
        {r.preregText && <details className="acc rules-plan"><summary><span className="acc-title">The written test plan, as frozen</span></summary>
          <div className="acc-body"><pre className="rules-plantext">{r.preregText}</pre></div></details>}
      </section>

      {r.experiment && <ExperimentCard r={r} />}

      {r.state !== "retired" && (
        <section className="card" aria-labelledby="wd-h">
          <h2 id="wd-h">What you can do</h2>
          <div className="rules-actions">
            {mayExperiment(r) && <Link to={`${ruleHref(r.id)}/experiment`} className="btn rules-btn primary">Run as a paper experiment…</Link>}
            <button type="button" disabled={copy.isPending} onClick={() => copy.mutate()}>{copy.isPending ? "Copying…" : "Copy as a new rule (a new test)"}</button>
            {!inTest && r.state !== "experiment" && !ask && <button type="button" className="danger" onClick={() => setAsk(true)}>Retire…</button>}
          </div>
          {inTest && <p className="muted rules-note">A rule in its test can be retired once its result is in.</p>}
          {ask && (
            <div className="banner rules-ask" role="alertdialog" aria-label="Retire this rule">
              <span>Retire “{r.name}”? It stays in Retired with its result; the test it used is not given back.</span>
              <span className="rules-actions">
                <button type="button" onClick={() => setAsk(false)}>Keep it</button>
                <button type="button" className="danger" disabled={retireIt.isPending} onClick={() => retireIt.mutate()}>{retireIt.isPending ? "Retiring…" : "Retire the rule"}</button>
              </span>
            </div>
          )}
          {retireIt.data === false && <p className="muted" role="status">Retiring needs the rule storage, which is not ready yet.</p>}
          {(retireIt.isError || copy.isError) && <p className="loss" role="alert">Not done: {String((retireIt.error ?? copy.error) as Error)}. Try again.</p>}
          {!mayExperiment(r) && r.state !== "experiment" && !(r.experiment && r.experiment.state !== "stopped") && <p className="muted rules-note">{whyNoExperiment(r)}</p>}
        </section>
      )}
      </div>
    </>
  );
}


/** #1582 (0087): the paper-experiment request, said as it is: requested, and nothing runs it yet; it can be cancelled
 *  while nothing ran. */
export function ExperimentCard({ r }: { r: StoredRule }) {
  const qc = useQueryClient();
  const [ask, setAsk] = useState(false);
  const e = r.experiment!;
  const cancel = useMutation({ mutationFn: () => rulesRpc.cancelRuleExperiment(r.id), onSuccess: (x) => {
    if (x === null) return;
    setAsk(false); void qc.invalidateQueries({ queryKey: ["rule", r.id] }); void qc.invalidateQueries({ queryKey: ["rules"] }); } });
  return (
    <section className="card rules-xp" aria-labelledby="xp-req-h">
      <h2 id="xp-req-h">{e.state === "requested" ? "Paper experiment requested: nothing runs it yet" : experimentLine(e)}</h2>
      {e.state === "requested" && <p style={{ marginTop: 0 }}>{e.runsOnPaper ? "Your request is recorded." : `Your request is recorded, but nothing in ${NAME} runs a paper experiment yet. No order list will come and nothing is traded until that part is switched on; ${NAME} will say so here.`}</p>}
      {e.state === "stopped" && <p style={{ marginTop: 0 }}>You cancelled the request. Nothing ran.</p>}
      <dl className="rule-lines">
        {e.requestedAt && <div><dt>Requested</dt><dd>{dateWord(e.requestedAt)}</dd></div>}
        {e.endsOn && <div><dt>Would end on</dt><dd>{dateWord(e.endsOn)}</dd></div>}
        {e.confirmFirst !== null && <div><dt>You confirm</dt><dd>the first {e.confirmFirst} weekly order lists before they are sent</dd></div>}
        <div><dt>Money</dt><dd>paper only</dd></div>
      </dl>
      {e.state === "requested" && !ask && <button type="button" onClick={() => setAsk(true)}>Cancel the request…</button>}
      {e.state === "requested" && ask && (
        <div className="banner rules-ask" role="alertdialog" aria-label="Cancel the paper-experiment request">
          <span>Cancel the request for “{r.name}”? Nothing has run. A rule has one request only, so to try again you copy it as a new rule.</span>
          <span className="rules-actions">
            <button type="button" onClick={() => setAsk(false)}>Keep the request</button>
            <button type="button" className="danger" disabled={cancel.isPending} onClick={() => cancel.mutate()}>{cancel.isPending ? "Cancelling…" : "Cancel the request"}</button>
          </span>
        </div>
      )}
      {cancel.data === null && <p className="muted" role="status">Cancelling needs a database update that isn't applied yet. Nothing runs the request meanwhile.</p>}
      {cancel.isError && <p className="loss" role="alert">Not cancelled: {cancelError(cancel.error)}</p>}
    </section>
  );
}
function cancelError(e: unknown): string {
  const code = String((e as { code?: unknown })?.code ?? "");
  if (code === "55000") return "a running experiment is stopped from its own page.";
  if (code === "P0002") return "this rule has no paper-experiment request.";
  return "check your connection and try again.";
}
