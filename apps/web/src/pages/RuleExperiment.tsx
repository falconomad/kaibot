// R7 Start a paper experiment and R8 Confirm this week's orders (#1342; audit5 6.7; decision 25 point 6).
// Built now, reachable only by their addresses (R7 from a passed rule's result) until the engine runner exists: the
// storage answers (kb_rule_start_experiment, kb_rule_orders) are null until then and the screens say so.
// #1474 (decision 25, 14 Dec): only a rule that passed its own test gets R7's form, also when opened by its address;
// the server refuses the rest too (0083, KB412) and every refusal is one sentence (lib/rules.experimentRefusal).
// R8: approve or skip the whole week; no stock or amount can be changed; no answer means nothing is sent.
import { newKey } from "../lib/intentkey";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { rulesRpc } from "../lib/rulesRpc";
import { getRule } from "../lib/rulesApi";
import { CONFIRM_FIRST, EXPERIMENT_MAX_MONTHS, addMonths, experimentLine, experimentRefusal, mayExperiment, nextMonday, ordersFrom, whyNoExperiment } from "../lib/rules";
import { levelLimits, levelName, pct1 } from "../lib/rule";
import { clock, dateWord, shares } from "../lib/fmt";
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

export function RuleConfirm() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const rule = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id), staleTime: 30_000 });
  const list = useQuery({ queryKey: ["rule-orders", id], queryFn: async () => ordersFrom(await rulesRpc.ruleOrders(id)) });
  const idem = useRef(newKey());
  const answer = useMutation({ mutationFn: (a: "approve" | "skip") => rulesRpc.answerRuleOrders(id, list.data!.week, a, idem.current),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["rule-orders", id] }); } });
  const name = rule.data?.name ?? "this rule";
  const l = list.data;
  return (
    <>
      <p className="rules-back"><Link to={ruleHref(id)}>‹ {rule.data?.name ?? "Rule"}</Link></p>
      <h1 className="page-title">Confirm this week's orders</h1>
      {list.isPending ? <span className="sk sk-card" role="status" aria-label="Loading the orders" />
        : list.isError ? <p className="banner" role="alert">Couldn't load the orders. Nothing is sent without your answer. <button type="button" className="linkbtn" onClick={() => { void list.refetch(); }}>Try again</button></p>
        : !l ? <p className="card muted">No order list is waiting. The first {CONFIRM_FIRST} weekly lists of a paper experiment come here for you to approve; nothing runs a paper experiment yet.</p>
        : (
          <section className="card" aria-labelledby="or-h">
            <h2 id="or-h">This week's orders for {name}{l.left !== null ? ` (${l.left} of ${CONFIRM_FIRST} confirmations left)` : ""}</h2>
            <ul className="rows rules-orders">
              {l.orders.map((o) => (
                <li key={`${o.side}${o.symbol}`}><div className="row">
                  <span className="rules-ordside">{o.side === "buy" ? "Buy" : "Sell"}</span>
                  <span className="row-mid"><b className="num">{o.symbol} · {shares(o.shares)}</b>
                    <span className="muted">{o.reason}{o.sharePct !== null ? ` · ${pct1(o.sharePct)} of the pot` : ""}</span></span>
                </div></li>
              ))}
            </ul>
            <p>You can approve or skip the week. You cannot change a stock or an amount.</p>
            <p className="muted">{l.deadline ? `Answer by ${dateWord(l.deadline)} ${clock(l.deadline)}.` : "Answer before the orders' time."} No answer: nothing is sent.</p>
            {l.answer ? <p role="status"><b>{l.answer === "approve" ? "Approved." : "Skipped."}</b> {l.answer === "approve" ? "The orders go out at their time." : "Nothing is sent this week."}</p> : (
              <div className="rule-sheet-actions">
                <button type="button" disabled={answer.isPending} onClick={() => answer.mutate("skip")}>Skip this week</button>
                <button type="button" className="primary" disabled={answer.isPending || !l.orders.length} onClick={() => answer.mutate("approve")}>
                  {answer.isPending ? "Sending…" : `Approve all ${l.orders.length} orders`}</button>
              </div>
            )}
            {answer.data === null && <p className="loss" role="alert">Answering needs the test runner, which is not ready yet. Nothing is sent.</p>}
            {answer.isError && <p className="loss" role="alert">Not sent: {String(answer.error)}. Nothing is sent without your answer. Try again.</p>}
          </section>
        )}
    </>
  );
}
