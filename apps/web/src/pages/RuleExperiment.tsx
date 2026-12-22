// R7 Start a paper experiment (#1342; audit5 6.7; decision 25 point 6), opened from a passed rule's result. Nothing in
// the engine runs a paper experiment yet: the request is recorded and the screen says so. N7-5 (#1604): R8 "Confirm
// this week's orders" had no link to it and is removed until the engine side is scheduled (git history keeps it).
// #1474 (decision 25, 14 Dec): only a rule that passed its own test gets R7's form, also when opened by its address;
// the server refuses the rest too (0083, KB412) and every refusal is one sentence (lib/rules.experimentRefusal).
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
import { serverNow } from "../lib/serverclock";
import { NAME } from "../brand/brand";
import { RULES, ruleHref } from "./Rules";
import "./rule.css";
import "./rules.css";

export function RuleExperiment() {
  const { id = "" } = useParams();
  const { run } = useRunCtx();
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id), staleTime: 30_000 });
  const start = nextMonday(new Date(serverNow()));
  const max = addMonths(start, EXPERIMENT_MAX_MONTHS);
  const [ends, setEnds] = useState(addMonths(start, 3));
  const [tick, setTick] = useState(false);
  // one key for this screen's start: a retry (after a refusal or a lost answer) sends the same key, so the server
  // answers the same request again instead of starting a second experiment
  const idem = useRef(newKey());
  const qc = useQueryClient();
  const go = useMutation({ mutationFn: () => rulesRpc.startRuleExperiment(id, ends, idem.current, CONFIRM_FIRST),
    onSuccess: (r) => { if (r !== null) { void qc.invalidateQueries({ queryKey: ["rule", id] }); void qc.invalidateQueries({ queryKey: ["rules"] }); } } });
  const level = run.level ?? "balanced";
  const lim = levelLimits(level);
  if (q.isPending) return <span className="sk sk-card" role="status" aria-label="Loading the rule" />;
  const r = q.data ?? null;
  const allowed = !!r && mayExperiment(r);
  const badEnd = !ends || ends <= start || ends > max;
  return (
    <>
      <p className="rules-back"><Link to={r ? ruleHref(r.id) : RULES}>‹ {r ? r.name : "Rules"}</Link></p>
      <h1 className="page-title">Start a paper experiment</h1>
      {!allowed && go.data == null && (r?.experiment
        ? <p className="banner" role="status">{experimentLine(r.experiment)}. <Link to={ruleHref(r.id)}>See {r.experiment.state === "requested" ? "or cancel " : ""}the request on the rule's page ›</Link></p>
        : <p className="banner" role="status">{r ? whyNoExperiment(r) : "This rule is not saved here."}</p>)}
      {/* #1582 (W6-20): nothing in the engine runs a paper experiment yet (0087 runs_on_paper false): say so first */}
      {(allowed || go.data != null) && <p className="banner rules-banner" role="note">Paper experiments are not switched on yet. Starting one records your request; nothing runs it, no order list comes and nothing is traded until that part of {NAME} exists. You can cancel the request on the rule's page.</p>}
      {(allowed || go.data != null) && <section className="card rules-form" aria-labelledby="xp-h">
        <h2 id="xp-h">{r?.name ?? "Rule"} on paper</h2>
        <p className="muted" style={{ marginTop: 0 }}>A labelled paper experiment: paper money only, with an end date. It never trades real money.</p>
        <label className="rules-label" htmlFor="xp-end">Ends on</label>
        <input id="xp-end" type="date" value={ends} min={addMonths(start, 1)} max={max} required onChange={(e) => setEnds(e.target.value)} aria-describedby="xp-end-n" />
        <p id="xp-end-n" className="muted rules-note">At most {EXPERIMENT_MAX_MONTHS} months, until {dateWord(max)}. You review it then.</p>
        <p className="rules-label">Retirement line</p>
        <p style={{ marginTop: "var(--sp-1)" }}>{NAME} ends the experiment if its pot falls {pct1(lim.endPct)} below its peak (from your level, {levelName(level)}).</p>
        <label className="rules-tickline"><input type="checkbox" checked={tick} onChange={(e) => setTick(e.target.checked)} />
          <span>I confirm each of the first {CONFIRM_FIRST} weekly order lists before they are sent.</span></label>
        {go.data === null && <p className="loss" role="alert">Paper experiments need a database update that isn't applied yet. Nothing was started.</p>}
        {go.isError && <p className="loss" role="alert">{experimentRefusal(go.error)}</p>}
        {go.data != null && <p role="status"><b>Requested.</b> Nothing runs it yet: it would run on paper from {dateWord(start)} until {dateWord(ends)} once paper experiments are switched on.{" "}
</p>}
        {/* B7-19 (#1677): the next screen is one clear step away: the rule's page, with the request's card */}
        {go.data != null && <p><Link to={ruleHref(id)} className="btn rules-btn primary">See or cancel the request on the rule's page ›</Link></p>}
        {go.data == null && <button type="button" className="primary rules-cta" disabled={!tick || badEnd || go.isPending} onClick={() => go.mutate()}>
          {go.isPending ? "Requesting…" : `Request it on paper from ${dateWord(start)}`}</button>}
        <p className="muted rules-note">{go.data != null ? "" : badEnd ? `Choose an end date before ${dateWord(max)}.` : !tick ? "Tick the confirmation to request it." : ""}</p>
      </section>}
    </>
  );
}
