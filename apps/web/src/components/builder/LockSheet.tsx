// R5 (decision 25; redrawn #1943): lock the rule and run its test. The sheet reads the rule back, asks for two ticks, and locks
// on a hold of 0.9 s (finger, mouse, Space or Enter); letting go early cancels. "Lock without holding" is the same lock by a
// plain tap, for anyone who cannot or does not want to hold. The lock is sent once; only the server's answer seals it.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { HueIcon } from "../HueIcon";
import { Sheet } from "../Sheet";
import { freeze, freezeError, getRule } from "../../lib/rulesApi";
import { editable, sentence, type Budget, type RuleFields } from "../../lib/rules";
import { NAME } from "../../brand/brand";
import { RULES, ruleHref } from "../../pages/Rules";
import "../ruleresult/ruleresult.css";
import { said } from "../../lib/writes";

export const HOLD_MS = 900;

export function LockSheet({ open, onClose, id, name, planSha, planText, fields, why, blocker, budget, ideasTested }: { open: boolean; onClose: () => void; id: string; name: string;
  planSha: string | null; planText: string | null; fields: RuleFields; why: string; blocker: string | null; budget: Budget | null; ideasTested: number | null }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [a, setA] = useState(false);
  const [b, setB] = useState(false);
  const [holding, setHolding] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const sent = useRef(false);
  const isOpen = useRef(open);
  isOpen.current = open;
  const sealed = useRef<HTMLDivElement>(null);
  const go = useMutation({
    mutationFn: async () => {
      try { return await freeze(id, planSha); }
      catch (e) {
        // W6-25 (#1599): "no longer a draft" after a lost answer: the first press locked it. Read it again and go there.
        if ((e as { code?: string })?.code === "55000") {
          const now = await getRule(id).catch(() => null);
          if (now && !editable(now)) return { rule: now, budget: null, already: true as const };
        }
        throw e;
      }
    },
    onSuccess: (r) => {
      if (!r) return;
      if ("already" in r) leave(r, ruleHref(r.rule?.id ?? id), { alreadyLocked: true });
      else if (!isOpen.current) leave(r, ruleHref(r.rule?.id ?? id)); // the sheet was closed while it was being locked
    },
    onSettled: (r) => { if (!r) sent.current = false; }, // refused or no storage: nothing was used, it may be tried again
  });
  const done = go.data && !("already" in go.data) ? go.data : null;
  /** The locked rule goes into the page's data only now: with it the builder gives way to the rule's own page. */
  function leave(r: NonNullable<typeof go.data>, to: string, state?: object) {
    if (r.rule) qc.setQueryData(["rule", r.rule.id], r.rule);
    void qc.invalidateQueries({ queryKey: ["rules"] });
    void qc.invalidateQueries({ queryKey: ["rule", id] });
    onClose();
    nav(to, state ? { state } : undefined);
    try { window.scrollTo({ top: 0 }); } catch { /* no layout (tests) */ } // the same address: nothing else moves the page up
  }
  const release = () => { if (timer.current) clearTimeout(timer.current); timer.current = null; setHolding(false); };
  useEffect(() => { if (open) { setA(false); setB(false); } else release(); }, [open]);
  useEffect(() => release, []); // eslint-disable-line react-hooks/exhaustive-deps
  // the message takes the focus, not a button: a key still held down from the lock must not press the next thing
  useEffect(() => { if (done) sealed.current?.focus(); }, [!!done]); // eslint-disable-line react-hooks/exhaustive-deps
  const ready = a && b && !blocker && !go.isPending && !done;
  const lock = () => { if (!ready || sent.current) return; sent.current = true; go.mutate(); };
  const latest = useRef(lock);
  latest.current = lock;
  const hold = () => { if (!ready || timer.current) return; setHolding(true); timer.current = setTimeout(() => { release(); latest.current(); }, HOLD_MS); };
  const isPress = (e: KeyboardEvent) => e.key === " " || e.key === "Enter";
  const idea = ideasTested !== null ? `It is your idea number ${ideasTested + 1}. Each` : "Each";
  const follow = () => { if (done) leave(done, ruleHref(done.rule?.id ?? id)); };
  const left = done?.budget;
  return (
    <Sheet open={open} onClose={done ? follow : onClose} title={done ? "Locked" : "Lock this rule and test it?"}>
      <div className="hue-why">
        <blockquote className="lk-rule"><b>{name}</b>{sentence(fields)}{done && <span className="lk-seal" aria-hidden="true"><HueIcon name="lock" size={30} /></span>}</blockquote>
        {done ? (
          <div className="lk-done" role="status" tabIndex={-1} ref={sealed}>
            <b>Locked. Its test is next.</b>
            <p className="muted">The rule and its written test plan are kept as they are.{left ? ` Tests left this month: ${left.left} of ${left.limit}.` : ""}</p>
            <div className="lk-acts">
              <button type="button" className="primary" onClick={follow}>Follow its test</button>
              <button type="button" onClick={() => leave(done, RULES)}>Back to Rules</button>
            </div>
          </div>
        ) : <>
          <p className="muted rules-note"><b>The idea:</b> “{why.trim()}”</p>
          {planText && <details className="acc rules-plan"><summary><span className="acc-title">The written test plan, as it will be locked</span></summary>
            <div className="acc-body"><pre className="rules-plantext">{planText}</pre></div></details>}
          <p className="muted rules-note">{NAME} judges the result after costs against the same amount in SPY, on ten years of past prices. The last part of those years is kept unseen.</p>
          <fieldset className="rules-ticks">
            <legend className="rules-label">What you agree to</legend>
            <label><input type="checkbox" checked={a} onChange={(e) => setA(e.target.checked)} data-autofocus="" />
              <span>After the test this rule cannot be edited. A changed rule is a new rule and a new test.</span></label>
            <label><input type="checkbox" checked={b} onChange={(e) => setB(e.target.checked)} />
              <span>This uses 1 of my {budget?.limit ?? 3} tests this month{budget ? ` (${budget.left} left)` : ""}. {idea} idea tested makes the bar for “more than luck” a little higher for all my ideas.</span></label>
          </fieldset>
          {go.isError && <p className="loss" role="alert">{said(go.error, `Not locked: ${freezeError(go.error)}. Nothing was used.`)}</p>}
          {go.data === null && <p className="loss" role="alert">Locking needs the rule storage, which is not ready yet. Nothing was used; your draft is kept.</p>}
          {blocker && <p className="muted" role="status">{blocker}</p>}
          <div className="lk-acts">
            <button type="button" className={`lk-hold${holding ? " on" : ""}`} data-no-drag="" disabled={!ready} aria-label="Hold to lock and run the test" style={{ "--lk-ms": `${HOLD_MS}ms` } as CSSProperties}
              onPointerDown={(e) => { if (e.button === 0) hold(); }} onPointerUp={release} onPointerLeave={release} onPointerCancel={release} onBlur={release} onContextMenu={(e) => e.preventDefault()}
              onKeyDown={(e) => { if (isPress(e)) { e.preventDefault(); if (!e.repeat) hold(); } }} onKeyUp={(e) => { if (isPress(e)) release(); }}>
              <svg viewBox="0 0 132 132" aria-hidden="true"><circle className="lk-track" cx="66" cy="66" r="61" /><circle className="lk-ring" cx="66" cy="66" r="61" pathLength="1" /></svg>
              <span className="lk-in" aria-hidden="true"><HueIcon name="lock" size={28} /><span>{go.isPending ? "Locking…" : holding ? "Keep holding" : "Hold to lock"}</span></span>
            </button>
            <button type="button" className={ready ? "primary" : undefined} disabled={!ready} onClick={lock}>{go.isPending ? "Locking…" : "Lock without holding"}</button>
            <button type="button" onClick={onClose}>Keep as draft</button>
          </div>
          {(!a || !b) && !blocker && <p className="muted rules-note">Tick both to lock.</p>}
        </>}
      </div>
    </Sheet>
  );
}
