// "Test it on past prices" (owner, 22 Dec 2026 10:32; contract kb_profile_trials / kb_profile_test_now): an optional
// setting of a Custom setup, on by default, and what the test said. It never blocks anything: no start waits for it, no
// result disables a button or asks for typed words. The server's "passed" is only "earned more after costs than the same
// amount in the S&P 500 with dividends", with no allowance for luck, so the words here never say "passed" and the look
// is never a tested rule's badge.
import { useId } from "react";
import type { Capabilities, Settings } from "./contract";
import { Icon, ICON } from "./icons";
import { Toggle } from "./inputs";
import { TEST_SWITCH, usePastTest } from "./usePastTest";

export function PastTestSwitch({ on, onChange, busy }: { on: boolean; onChange: (v: boolean) => void; busy: boolean }) {
  const id = useId();
  return (
    <div className="cp-test">
      <span className="cp-test-ic" aria-hidden="true"><Icon d={ICON.trend} size={19} /></span>
      <span className="cp-row-name"><b>{TEST_SWITCH.name}</b>
        <span id={id} className="muted cp-sent">{TEST_SWITCH.text}</span></span>
      <Toggle name={TEST_SWITCH.name} on={on} describedBy={id} disabled={busy} onChange={onChange} />
    </div>
  );
}

export function PastTest({ caps, id, version, eff }: { caps: Capabilities; id: number; version: number; eff: Settings }) {
  const w = usePastTest(caps, id, version, eff);
  if (!w) return null;
  return (
    <section className="cp-test-res" aria-label="Test on past prices" data-state={w.state}>
      <span className="cp-test-ic" aria-hidden="true"><Icon d={ICON.trend} size={19} /></span>
      <div className="cp-row-name">
        <div role="status"><b>{w.head}</b>{w.lines.map((l) => <p key={l} className="muted cp-sent">{l}</p>)}</div>
        {w.sectors && <p className="muted cp-sent">{w.sectors}</p>}
        {w.left && <p className="muted cp-sent">{w.left}</p>}
        {w.error && <p className="cp-err" role="alert">{w.error}</p>}
        {w.canAsk && <button type="button" disabled={w.busy} onClick={w.ask}>{w.busy ? TEST_SWITCH.busy : TEST_SWITCH.ask}</button>}
      </div>
    </section>
  );
}
