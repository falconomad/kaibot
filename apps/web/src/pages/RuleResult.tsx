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
import {
  NOT_YET, copyName, editable, factsLine, mayExperiment, readBack, tiles, verdict, type Result, type StoredRule,
} from "../lib/rules";
import { dateWord } from "../lib/fmt";
import { NAME } from "../brand/brand";
import { RuleBuilder } from "./RuleBuilder";
import { isDraft, type Draft } from "../lib/ruleDraft";
import { RULES, ruleHref } from "./Rules";
import "./rule.css";
import "./rules.css";

/** /rule/rules/new and /rule/rules/:id: the builder for a draft, the result for a frozen rule. */
export function RuleScreen() {
  const { id } = useParams();
  const st = useLocation().state as { born?: boolean; draft?: Draft } | null;
  const born = st?.born === true;
  // R9: a draft from "Describe an idea" on R3 arrives in the address's state and fills the new rule once
  const draft = isDraft(st?.draft) ? st.draft : null;
  const isNew = !id || id === "new";
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id!), enabled: !isNew, staleTime: 30_000 });
  if (isNew) return <RuleBuilder key="new" rule={null} draft={draft} />;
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
      <div className="rules-result">
      <section className={`card rules-verdict ${r.state}`} aria-labelledby="vd-h">
        <h2 id="vd-h">{v.head}</h2>
        <p style={{ margin: 0 }}>{v.body}</p>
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
          {res && res.series.length > 1 ? <ResultChart res={res} /> : <p className="muted" style={{ margin: 0 }}>The chart is {NOT_YET}.</p>}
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
          {!mayExperiment(r) && r.state !== "experiment" && <p className="muted rules-note">Only a rule that passed its own test can run as a paper experiment.</p>}
        </section>
      )}
      </div>
    </>
  );
}

/** The rule and SPY at the same invested share, indexed to 100, with a below-peak strip under it. Pot line in the pot
 *  colour, SPY dotted (charts_v1); no gain or loss colours. */
function ResultChart({ res }: { res: Result }) {
  const W = 640, H = 200, S = 44;
  const s = res.series;
  const r0 = s[0].rule, p0 = s[0].spy;
  const rule = s.map((x) => (x.rule / r0) * 100), spy = s.map((x) => (x.spy / p0) * 100);
  const lo = Math.min(...rule, ...spy), hi = Math.max(...rule, ...spy);
  const xs = (i: number) => (i / (s.length - 1)) * W;
  const ys = (v: number) => H - 8 - ((v - lo) / (hi - lo || 1)) * (H - 16);
  const path = (vs: number[]) => vs.map((v, i) => `${i ? "L" : "M"}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`).join(" ");
  let peak = -Infinity;
  const dd = rule.map((v) => { peak = Math.max(peak, v); return (peak - v) / peak; });
  const ddMax = Math.max(...dd, 0.0001);
  const strip = `M0,${H + 8} ` + dd.map((d, i) => `L${xs(i).toFixed(1)},${(H + 8 + (d / ddMax) * (S - 12)).toFixed(1)}`).join(" ") + ` L${W},${H + 8} Z`;
  const last = rule.at(-1)!, lastSpy = spy.at(-1)!;
  return (
    <figure className="rules-chart" style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H + S}`} preserveAspectRatio="none" role="img" aria-label={`From 100 at the start: the rule ends at ${last.toFixed(0)}, the same amount in SPY at ${lastSpy.toFixed(0)}. Below: how far the rule was below its peak, deepest ${(ddMax * 100).toFixed(1)}%.`}>
        <path d={path(spy)} fill="none" stroke="var(--s-spy)" strokeWidth="2" strokeDasharray="2 4" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        <path d={path(rule)} fill="none" stroke="var(--s-pot)" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        <path d={strip} fill="var(--surface-2)" stroke="var(--rule-strong)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="muted rules-note">
        <span className="rules-key pot" aria-hidden="true" /> the rule · <span className="rules-key spy" aria-hidden="true" /> the same amount in SPY · grey: below its peak
        {s.length > 1 && <> · {dateWord(s[0].d)} to {dateWord(s.at(-1)!.d)}</>}
      </figcaption>
    </figure>
  );
}
