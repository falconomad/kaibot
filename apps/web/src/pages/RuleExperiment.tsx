// R7 Start a paper experiment (#1342; audit5 6.7; decision 25 point 6), opened from a passed rule's result. Nothing in
// the engine runs a paper experiment yet: the request is recorded and the screen says so. N7-5 (#1604): R8 "Confirm
// this week's orders" had no link to it and is removed until the engine side is scheduled (git history keeps it).
// #1474 (decision 25, 14 Dec): only a rule that passed its own test gets R7's form, also when opened by its address;
// the server refuses the rest too (0083, KB412) and every refusal is one sentence (lib/rules.experimentRefusal).
import { Go } from "../components/Signs";
import { Back } from "../components/Back";
import { newKey } from "../lib/intentkey";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { rulesRpc } from "../lib/rulesRpc";
import { getRule } from "../lib/rulesApi";
import { CONFIRM_FIRST, EXPERIMENT_MAX_MONTHS, addMonths, experimentLine, experimentRefusal, mayExperiment, nextMonday, whyNoExperiment } from "../lib/rules";
import { levelLimits, levelName, pct1 } from "../lib/rule";
import { dateWord } from "../lib/fmt";
import { EXPERIMENT } from "../lib/ruleWords";
import { addDays } from "../lib/nyse";
import { serverNow } from "../lib/serverclock";
import { NAME } from "../brand/brand";
import { RULES, ruleHref } from "./Rules";
import "./rule.css";
import "./rules.css";
import "./ruleview.css";
import "../components/hues.css";
import "../components/ruleresult/ruleresult.css";
import { mayHaveArrived, writeFailed } from "../lib/errorwords";

const { weeksMin: WEEKS_MIN, weeksMax: WEEKS_MAX } = EXPERIMENT;

export function RuleExperiment() {
  const { id = "" } = useParams();
  const { run } = useRunCtx();
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id), staleTime: 30_000 });
  const start = nextMonday(new Date(serverNow()));
  const max = addMonths(start, EXPERIMENT_MAX_MONTHS);
  // #1943: whole weeks from the start, 5 to 26; the request carries the date (never past the six months)
  const [weeks, setWeeks] = useState<number>(EXPERIMENT.weeksStart);
  const last = addDays(start, weeks * 7), ends = last > max ? max : last;
  const [tick, setTick] = useState(false);
  // one key for this screen's start: a retry (after a refusal or a lost answer) sends the same key, so the server
  // answers the same request again instead of starting a second experiment
  const idem = useRef(newKey());
  const qc = useQueryClient();
  const reread = () => { void qc.invalidateQueries({ queryKey: ["rule", id] }); void qc.invalidateQueries({ queryKey: ["rules"] }); };
  const go = useMutation({ mutationFn: () => rulesRpc.startRuleExperiment(id, ends, idem.current, CONFIRM_FIRST),
    onSuccess: (r) => { if (r !== null) reread(); }, onError: (e) => { if (mayHaveArrived(e)) reread(); } }); // it may be requested already: show what is true now
  const level = run.level ?? "balanced";
  const lim = levelLimits(level);
  if (q.isPending) return <span className="sk sk-card" role="status" aria-label="Loading the rule" />;
  if (q.data === undefined) return <><Back to={RULES} label="Rules"><h1 className="page-title">Start a paper experiment</h1></Back>
    <p className="banner" role="alert">Couldn't load this rule. {NAME} keeps trading.{" "}<button type="button" className="linkbtn" onClick={() => { void q.refetch(); }}>Try again</button></p></>;
  const r = q.data;
  const allowed = !!r && mayExperiment(r);
  return (
    <>
      <Back to={r ? ruleHref(r.id) : RULES} label={r ? r.name : "Rules"}><h1 className="page-title">Start a paper experiment</h1></Back>
      {!allowed && go.data == null && (r?.experiment
        ? <p className="banner" role="status">{experimentLine(r.experiment)}. <Link to={ruleHref(r.id)}>See {r.experiment.state === "requested" ? "or cancel " : ""}the request on the rule's page<Go /></Link></p>
        : <p className="banner" role="status">{r ? whyNoExperiment(r) : "This rule is not saved here."}</p>)}
      {/* #1582 (W6-20): nothing in the engine runs a paper experiment yet (0087 runs_on_paper false): say so first */}
      {(allowed || go.data != null) && <p className="banner rules-banner" role="note">{EXPERIMENT.off}</p>}
      {(allowed || go.data != null) && <section className="card rules-form" aria-labelledby="xp-h">
        <h2 id="xp-h">{r?.name ?? "Rule"} on paper</h2>
        <p className="muted" style={{ marginTop: 0 }}>{EXPERIMENT.about}</p>
        <div className="hue-look">
          <div className="rx-end"><span><span className="muted">Ends on</span><br /><b role="status">{dateWord(ends)}</b></span>
            <button type="button" aria-label="One week shorter" disabled={weeks <= WEEKS_MIN || go.data != null} onClick={() => setWeeks(weeks - 1)}>−</button>
            <button type="button" aria-label="One week longer" disabled={weeks >= WEEKS_MAX || go.data != null} onClick={() => setWeeks(weeks + 1)}>+</button></div>
          <div className="rx-weeks" aria-hidden="true">{Array.from({ length: WEEKS_MAX }, (_, i) => <i key={i} className={i < weeks ? (i < CONFIRM_FIRST ? "on yes" : "on") : undefined}>{i < CONFIRM_FIRST ? i + 1 : ""}</i>)}</div>
          <input type="range" className="rr-read" min={WEEKS_MIN} max={WEEKS_MAX} value={weeks} disabled={go.data != null} aria-label="Length of the experiment" aria-valuetext={`${weeks} weeks, until ${dateWord(ends)}`} onChange={(e) => setWeeks(Number(e.target.value))} />
          <p className="muted rules-note"><b>{weeks} weeks</b> from {dateWord(start)}. At most {EXPERIMENT_MAX_MONTHS} months, until {dateWord(max)}. The {CONFIRM_FIRST} filled weeks wait for your yes.</p>
        </div>
        <p className="rules-label">Retirement line</p>
        <svg className="rx-line" viewBox="0 0 324 60" preserveAspectRatio="none" fill="none" aria-hidden="true"><path d="M0 18 L40 12 L80 20 L120 10 L160 24 L200 16 L240 27 L280 20 L324 24" stroke="var(--s-pot)" strokeWidth="3" /><path d="M0 52 H324" stroke="var(--loss)" strokeWidth="2" strokeDasharray="6 5" /></svg>
        <p style={{ marginTop: "var(--sp-1)" }}>{NAME} ends the experiment if its pot falls {pct1(lim.endPct)} below its peak (from your level, {levelName(level)}).</p>
        <label className="rules-tickline"><input type="checkbox" checked={tick} onChange={(e) => setTick(e.target.checked)} />
          <span>{EXPERIMENT.confirm(CONFIRM_FIRST)}</span></label>
        {go.data === null && <p className="loss" role="alert">Paper experiments need a database update that isn't applied yet. Nothing was started.</p>}
        {go.isError && <p className="loss" role="alert">{writeFailed(go.error, experimentRefusal(go.error))}</p>}
        {go.data != null && <p role="status"><b>Requested.</b> Nothing runs it yet: it would run on paper from {dateWord(start)} until {dateWord(ends)} once paper experiments are switched on.{" "}
</p>}
        {/* B7-19 (#1677): the next screen is one clear step away: the rule's page, with the request's card */}
        {go.data != null && <p><Link to={ruleHref(id)} className="btn rules-btn primary">See or cancel the request on the rule's page<Go /></Link></p>}
        {go.data == null && <p className="muted" style={{ margin: "0 0 var(--sp-2)" }}>On paper from {dateWord(start)}.</p>}
        {go.data == null && <button type="button" className="primary rules-cta" disabled={!tick || go.isPending} onClick={() => go.mutate()}>
          {go.isPending ? "Requesting…" : "Request it"}</button>}
        <p className="muted rules-note">{go.data != null ? "" : !tick ? "Tick the confirmation to request it." : ""}</p>
      </section>}
    </>
  );
}
