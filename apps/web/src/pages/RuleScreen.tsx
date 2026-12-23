// R6 Test result (#1342; audit5 6.7): the verdict sentence first, in words; four tiles, never more; always against the
// same amount in SPY at the rule's own invested share; no table of variants, no sort by return, no "improve" hint;
// the idea count in the header. States: queued (the runner starts after the 16 Dec release), being tested, could not
// run (what is missing), did not pass, passed on its own, paper experiment, retired.
// Also the screen a draft or a frozen rule opens on (RuleScreen), and R7 / R8 behind their own addresses: they are
// not linked from the menu until the engine runner exists.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { getRule, retire, saveDraft } from "../lib/rulesApi";
import { rulesRpc } from "../lib/rulesRpc";
import {
  NOT_YET, copyName, editable, experimentLine, factsLine, mayExperiment, noteLine, readBack, verdict, whyNoExperiment, type StoredRule,
} from "../lib/rules";
import { waitedLine } from "../lib/ruleWait";
import { dateWord } from "../lib/fmt";
import { NAME } from "../brand/brand";
import { RuleBuilder } from "./RuleBuilder";
import { isDraft, type Draft } from "../lib/ruleDraft";
import { templateOf } from "../lib/ruleTemplates";
import { RULES, ruleHref } from "./Rules";
import { ResultChart } from "../components/ResultChart";
import { ListCard, ListRow, SectionHead, StatusCard } from "../components/Cards";
import { PathMarks } from "../components/PathMarks";
import { markRows, markWord, type MarkRow } from "../lib/ruleMarks";
import { ROAD_DETAIL, nextStep, track } from "../lib/ruletrack";
import { VIEW_ICON, figures, markView, pathOf, verdictView } from "../lib/rulesview";
import { Sheet } from "../components/Sheet";
import { MIN } from "../lib/poll";
import "./rule.css";
import "./rules.css";
import "./ruleview.css";
import "../components/hues.css";
import "../components/ruleresult/ruleresult.css";
import { said } from "../lib/writes";

/** B7-5 (#1622): a rule waiting for or in its test is read again every minute while the page is open (never in the
 *  background); any other state is read once. */
export const rulePollMs = (r: StoredRule | null | undefined): number | false => (r && (r.state === "queued" || r.state === "testing") ? MIN : false);

const pollRule = (q: { state: { data?: StoredRule | null } }) => rulePollMs(q.state.data);

/** /rule/rules/new and /rule/rules/:id: the builder for a draft, the result for a locked rule. */
export function RuleScreen() {
  const { id } = useParams();
  const st = useLocation().state as { born?: boolean; draft?: Draft; template?: string; alreadyLocked?: boolean } | null;
  const born = st?.born === true;
  // R9: a draft from "Describe an idea" on R3 arrives in the address's state and fills the new rule once
  const draft = isDraft(st?.draft) ? st.draft : null;
  // C7-2 (#1611): an example from "Start from" on R3 fills the new rule the same way, each field marked suggested
  const template = draft ? null : templateOf(st?.template);
  const isNew = !id || id === "new";
  // B7-11 (#1628): "Use in a new rule" from Stock lists opens the builder with that list chosen
  const [sp] = useSearchParams();
  const startList = isNew && !draft && !template ? sp.get("list") : null;
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id!), enabled: !isNew, staleTime: 30_000,
    refetchInterval: pollRule, refetchIntervalInBackground: false });
  // B7-5: when the result comes in while the page is open, the library learns it too
  const qcs = useQueryClient();
  const was = useRef<string | null>(null);
  const st8 = q.data?.state ?? null;
  useEffect(() => {
    if (was.current && st8 && was.current !== st8) void qcs.invalidateQueries({ queryKey: ["rules"] });
    was.current = st8;
  }, [st8, qcs]);
  if (isNew) return <RuleBuilder key="new" rule={null} draft={draft} template={template} startList={startList} />;
  if (q.isPending) return <span className="sk sk-card" role="status" aria-label="Loading the rule" />;
  if (q.isError) return <p className="banner" role="alert">Couldn't load this rule. {NAME} keeps trading.{" "}
    <button type="button" className="linkbtn" onClick={() => { void q.refetch(); }}>Try again</button></p>;
  if (!q.data) return <NotFound />;
  return editable(q.data) ? <RuleBuilder key={born ? "new" : q.data.id} rule={q.data} /> : <RuleResult rule={q.data} already={st?.alreadyLocked === true} />;
}

function NotFound() {
  return (<>
    <p className="rules-back"><Link to={RULES}>‹ Rules</Link></p>
    <h1 className="page-title">Rule not found</h1>
    <p className="muted">This rule is not saved here. Rules kept on another device before the rule storage was ready stay on that device.</p>
  </>);
}

/** This minute's time (ms), moving on each minute while `on`. */
function useMinute(on: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!on) return;
    const t = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(t);
  }, [on]);
  return now;
}

export function RuleResult({ rule: r, already = false }: { rule: StoredRule; already?: boolean }) {
  const v = verdictView(r);
  const res = r.result;
  // 0073 retires only drafts and tested rules; a frozen rule (queued, testing, could not run) waits for its result
  const inTest = ["queued", "testing", "could_not_run"].includes(r.state);
  const hasResult = ["did_not_pass", "passed", "experiment", "retired"].includes(r.state) && !!res;
  const qc = useQueryClient();
  const nav = useNavigate();
  const [ask, setAsk] = useState(false);
  const note = (r.state === "queued" || r.state === "testing") ? noteLine(r.resultNote) : null;
  // B7-5 (#1622): how long it has waited, counted on by the minute while the page is open (the rule itself is read
  // again every minute: rulePollMs)
  const now = useMinute(r.state === "queued" || r.state === "testing");
  const waited = waitedLine(r, now);
  const retireIt = useMutation({ mutationFn: () => retire(r.id), onSuccess: () => {
    void qc.invalidateQueries({ queryKey: ["rules"] }); void qc.invalidateQueries({ queryKey: ["rule", r.id] }); setAsk(false); } });
  const copy = useMutation({ mutationFn: () => saveDraft(null, copyName(r.name), r.fields, r.why), onSuccess: (s) => {
    void qc.invalidateQueries({ queryKey: ["rules"] }); nav(ruleHref(s.id)); } });
  const tested = r.result?.testedOn ?? null;
  const head = [tested ? `Tested ${dateWord(tested)}` : r.frozenAt ? `Locked ${dateWord(r.frozenAt)}` : "Locked",
    tested ? "locked" : null, r.ideaNo ? `idea ${r.ideaNo} of yours` : null].filter(Boolean).join(" · ");
  const facts = factsLine(res);
  const waits = r.state === "queued" || r.state === "testing";
  const [sheet, setSheet] = useState<"bar" | "path" | MarkRow | null>(null);
  const marks = hasResult ? markRows(r) : [];
  const explo = r.exploratoryOnly && r.fields.universe === "list";
  const small = (t: ReactNode) => <span className="rv-line">{t}</span>;
  const copyIt = { label: copy.isPending ? "Copying…" : "Copy into a draft", run: () => copy.mutate() };
  return (
    <>
      <p className="rules-back"><Link to={RULES}>‹ Rules</Link></p>
      <div className="rules-reshead">
        <h1 className="page-title">{r.name}</h1>
        <p className="muted num" style={{ margin: 0 }}>{head}</p>
      </div>
      {/* W6-25 (#1599): the first press locked it and its answer was lost; say what happened, not "nothing was used" */}
      {already && <p className="banner rules-banner" role="status">It was already locked: your first press went through and used 1 test. Nothing more was used.</p>}
      <StatusCard icon={VIEW_ICON[v.icon]} tone={v.tone} title={v.title} line={v.line} share={v.share ?? undefined} label="The test">
        <ul className="lc-more">
          {waits && <ListRow icon={VIEW_ICON.info} title={small(verdict(r).body)} />}
          {waited && <ListRow icon={VIEW_ICON.clock} title={small(<span className="num rules-waited">{waited}</span>)} />}
          {/* W6-28 (#1599): the server's own status line, as it sends it */}
          {note && <ListRow icon={VIEW_ICON.doc} title={small(<span role="status">{NAME}'s queue says: {note}</span>)} />}
          {/* #1702 (verdict rules 2): a hand-picked list is exploratory only, and why a rule cannot pass, in words */}
          {explo && <ListRow icon={VIEW_ICON.eye} tone="amber" title="Exploratory only" sub="A rule on a hand-picked list cannot pass: the list was chosen today, with hindsight. Its test shows what happened, nothing more." />}
          {(r.cannotPassBecause?.length ?? 0) > 0 && <ListRow icon={VIEW_ICON.warn} tone="amber" title="Why it cannot pass" sub={r.cannotPassBecause!.join(" ")} />}
          {/* B7-9 (#1626): the bar's height in one line; the whole of it in the sheet */}
          {v.info && <ListRow icon={VIEW_ICON.info} title={small(v.info)} onPress={() => setSheet("bar")} />}
        </ul>
      </StatusCard>
      <PathMarks marks={pathOf(r.state)} label="Where this rule stands" onPress={() => setSheet("path")} />

      {r.state !== "retired" && <div className="rv-do">
        {mayExperiment(r) ? <Link to={`${ruleHref(r.id)}/experiment`} className="btn rules-btn primary rv-main">Run as a paper experiment…</Link>
          : hasResult && <button type="button" className="primary rv-main" disabled={copy.isPending} onClick={copyIt.run}>{copyIt.label}</button>}
        <p className="rv-next">{nextStep(r.state)}</p>
      </div>}

      {marks.length > 0 && <section aria-labelledby="mk-h" className="rv-group">
        <SectionHead id="mk-h" count={`${marks.filter((m) => m.met).length} of ${marks.length} met`}>The five marks</SectionHead>
        <ListCard label="The five marks">{marks.map((m) => { const k = markView(m.met); return (
          <ListRow key={m.id} lead={<span className={`lc-chip rv-round tn-${k.tone}`} aria-hidden="true"><svg className="lc-ic" width="15" height="15" viewBox="0 0 24 24"><path d={VIEW_ICON[k.icon]} /></svg></span>}
            title={m.title} end={<b className={`rv-word tn-${k.tone}`}>{k.word}</b>} onPress={() => setSheet(m)} />); })}</ListCard>
      </section>}

      {hasResult && <>
        <section aria-labelledby="nu-h" className="rv-group">
          <SectionHead id="nu-h" count="against SPY">In numbers</SectionHead>
          <ul className="rules-tilerow" aria-label="The test in four figures">
            {figures(r).map((t) => <li key={t.label} className={`lc rules-figure tn-${t.tone}`}><span className="rv-label">{t.label}</span><b className="num">{t.value}</b><span className="muted">{t.note}</span></li>)}
          </ul>
        </section>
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
            <p id="fc-why" className="muted rules-note">The final check on the unseen years is not switched on yet.</p></>}
        </section>
      </>}

      <div className="rules-result">
      <section className="card" aria-labelledby="rd-h">
        <h2 id="rd-h">The rule, as locked</h2>
        <dl className="rule-lines">{(r.readback ?? readBack(r.fields)).map((l) => <div key={l.label}><dt>{l.label}</dt><dd>{l.text}</dd></div>)}</dl>
        {r.why && <p className="muted" style={{ marginBottom: 0 }}><b>The idea:</b> “{r.why}”</p>}
        {r.preregText && <details className="acc rules-plan"><summary><span className="acc-title">The written test plan, as locked</span></summary>
          <div className="acc-body"><pre className="rules-plantext">{r.preregText}</pre></div></details>}
      </section>

      {r.experiment && <ExperimentCard r={r} />}

      {r.state !== "retired" && (
        <section aria-labelledby="wd-h" className="rv-group">
          <SectionHead id="wd-h">What you can do</SectionHead>
          <ListCard label="What you can do">
            {(mayExperiment(r) || !hasResult) && <ListRow icon={VIEW_ICON.doc} tone="blue" title={<span className={copy.isPending ? "muted" : undefined}>{copyIt.label}</span>} sub="A new rule, and a new test" onPress={() => { if (!copy.isPending) copyIt.run(); }} />}
            {!inTest && r.state !== "experiment" && <ListRow icon={VIEW_ICON.box} tone="red" danger title="Retire…" sub="It stays in Retired with its result" onPress={() => setAsk(true)} />}
            {inTest && <ListRow icon={VIEW_ICON.info} title={small("A rule in its test can be retired once its result is in.")} />}
            {!mayExperiment(r) && r.state !== "experiment" && !(r.experiment && r.experiment.state !== "stopped") && <ListRow icon={VIEW_ICON.lock} title="On paper" sub={whyNoExperiment(r)} />}
          </ListCard>
          {/* W6-34 (#1599): a real sheet: focus moves into it, Escape and the backdrop close it */}
          <Sheet open={ask} onClose={() => setAsk(false)} title="Retire this rule?">
            <p style={{ marginTop: 0 }}>Retire “{r.name}”? It stays in Retired with its result; the test it used is not given back.</p>
            <div className="rule-sheet-actions">
              <button type="button" onClick={() => setAsk(false)} data-autofocus="">Keep it</button>
              <button type="button" className="danger" disabled={retireIt.isPending} onClick={() => retireIt.mutate()}>{retireIt.isPending ? "Retiring…" : "Retire the rule"}</button>
            </div>
          </Sheet>
          {retireIt.data === false && <p className="muted" role="status">Retiring needs the rule storage, which is not ready yet.</p>}
          {(retireIt.isError || copy.isError) && <p className="loss" role="alert">{said(retireIt.error ?? copy.error, `Not done: ${String((retireIt.error ?? copy.error) as Error)}. Try again.`)}</p>}
        </section>
      )}

      <Sheet open={sheet === "bar"} onClose={() => setSheet(null)} title="How high the bar is">
        <p style={{ margin: 0 }}>This is your idea number {r.ideaNo}, and number {res?.ideaProgramme} tested in {NAME} so far
          {res?.passMark ? `. To count as more than luck, a result now has to clear ${res.passMark}` : ""}. The more ideas are tested, the higher that bar: with many tries, one of them looks good by chance.</p>
      </Sheet>
      <Sheet open={sheet === "path"} onClose={() => setSheet(null)} title="Where this rule stands">
        <ol className="rv-road">{track(r.state).map((x, i) => <li key={x.title}><b>{x.title}</b><span className="muted">{ROAD_DETAIL[i]}</span></li>)}</ol>
      </Sheet>
      <Sheet open={typeof sheet === "object" && sheet !== null} onClose={() => setSheet(null)} title={typeof sheet === "object" && sheet ? sheet.title : ""}>
        {typeof sheet === "object" && sheet && <p style={{ margin: 0 }}><b>{markWord(sheet.met)[0].toUpperCase() + markWord(sheet.met).slice(1)}.</b> {sheet.found} <span className="muted">{sheet.ask}</span></p>}
      </Sheet>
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
      {cancel.isError && <p className="loss" role="alert">{said(cancel.error, `Not cancelled: ${cancelError(cancel.error)}`)}</p>}
    </section>
  );
}
function cancelError(e: unknown): string {
  const code = String((e as { code?: unknown })?.code ?? "");
  if (code === "55000") return "a running experiment is stopped from its own page.";
  if (code === "P0002") return "this rule has no paper-experiment request.";
  return "check your connection and try again.";
}
