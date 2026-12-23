// "Test it on past prices" (owner, 22 Dec 2026 10:32; contract kb_profile_trials / kb_profile_test_now): an optional
// setting of a Custom setup, on by default, and what the test said. It never blocks anything: no start waits for it, no
// result disables a button or asks for typed words. The server's "passed" is only "earned more after costs than the same
// amount in the S&P 500 with dividends", with no allowance for luck, so the words here never say "passed" and the look
// is never a tested rule's badge.
import { useId } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Capabilities, ProfileTrial, Settings } from "./contract";
import { Icon, ICON } from "./icons";
import { label } from "./model";
import { Toggle } from "./inputs";
import { profilesRpc } from "./profilesRpc";
import { said } from "../../lib/writes";

export const TEST_KEY = "test_on_past_prices";
export const trialsKey = (id: number) => ["profiles", "trials", id] as const;
/** #2051: the Mac takes the queue once each weekday (New York), at most this many (ops/runner/queue.yaml, profile-trials-<weekday>). */
const TESTS_A_DAY = 3;
const CAN_RUN = "You can still run it on paper.";
const LUCK = "One look at the past. It can be luck.";

/** The server knows the setting: older ones have no such test to switch. */
export const hasTest = (caps: Capabilities) => caps.fields.some((f) => f.key === TEST_KEY);
export const testOn = (caps: Capabilities, eff: Settings) => hasTest(caps) && eff[TEST_KEY] !== false;

export function PastTestSwitch({ on, onChange, busy }: { on: boolean; onChange: (v: boolean) => void; busy: boolean }) {
  const id = useId();
  return (
    <div className="cp-test">
      <span className="cp-test-ic" aria-hidden="true"><Icon d={ICON.trend} size={19} /></span>
      <span className="cp-row-name"><b>Test it on past prices</b>
        <span id={id} className="muted cp-sent">Your Mac tries this setup once on past prices. You can start without it, and also if it does not pass.</span></span>
      <Toggle name="Test it on past prices" on={on} describedBy={id} disabled={busy} onChange={onChange} />
    </div>
  );
}

const pct = (n: number) => `${n < 0 ? "−" : "+"}${Math.abs(n).toFixed(1)}%`;
const isNum = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);

/** How it was tested, the fall, and the slightly different settings: a range, never which one did best (Amendment 9). */
function more(t: ProfileTrial): string[] {
  const r = t.result, o = r?.options, n = r?.nearby, out: string[] = [];
  if (o) out.push(`Tested with $${o.pot.toLocaleString("en-US")} and ${o.costs} trading costs.`);
  if (isNum(r?.max_drawdown_pct)) out.push(`Largest fall ${pct(-r.max_drawdown_pct)}${isNum(r.spy_same_amount_max_drawdown_pct) ? `; the same amount in the S&P 500: ${pct(-r.spy_same_amount_max_drawdown_pct)}` : ""}.${isNum(r.trades) ? ` Bought a stock ${r.trades.toLocaleString("en-US")} times.` : ""}`);
  if (n?.cagr_pct) out.push(`With slightly different numbers (${n.ran} tried): from ${pct(n.cagr_pct.lowest)} to ${pct(n.cagr_pct.highest)} a year; ${n.beat_spy} of ${n.ran} beat the S&P 500.`);
  else if (n) out.push("The slightly different numbers could not be tried.");
  if (isNum(t.looks) && t.looks > 1) out.push(`${t.looks} setups of this rule have been tried so far. The more you try, the more often one looks good by luck.`);
  return out;
}

/** What to say about one version's test. */
export function testWords(t: ProfileTrial): { head: string; lines: string[] } {
  const r = t.result;
  const beat = t.state === "passed";
  switch (t.state) {
    case "not_tested": return { head: "Not tested on past prices", lines: [CAN_RUN] };
    case "waiting": return { head: "Waiting for its test on past prices", lines: [`Your Mac tests saved versions once each weekday, up to ${TESTS_A_DAY} a day. You do not have to wait for it.`] };
    case "running": return { head: "Being tested on past prices now", lines: ["You do not have to wait for it."] };
    case "could_not_run": return { head: "The test on past prices could not run", lines: [...(r?.missing ? [`Why: ${r.missing}.`.replace(/\.\.$/, ".")] : []), CAN_RUN] };
    default: return { head: beat ? "Beat the S&P 500 on past prices" : "Did not beat the S&P 500 on past prices", lines: [
      ...(isNum(r?.cagr_pct) && isNum(r?.spy_same_amount_cagr_pct)
        ? [`${pct(r.cagr_pct)} a year after costs; the same amount in the S&P 500 with dividends: ${pct(r.spy_same_amount_cagr_pct)}${r.window ? ` (${r.window.from.slice(0, 4)} to ${r.window.to.slice(0, 4)})` : ""}.`] : []),
      ...more(t), ...(beat ? [LUCK] : [LUCK, CAN_RUN])] };
  }
}

export function PastTest({ caps, id, version }: { caps: Capabilities; id: number; version: number }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: trialsKey(id), queryFn: () => profilesRpc.trials(id), enabled: hasTest(caps), retry: false,
    refetchInterval: (x) => (x.state.data?.some((t) => t.state === "waiting" || t.state === "running") ? 30_000 : false) });
  const now = useMutation({ mutationFn: () => profilesRpc.testNow(id, version), onSettled: () => qc.invalidateQueries({ queryKey: trialsKey(id) }) });
  const t = q.data?.find((x) => x.version === version);
  if (!t) return null;
  const w = testWords(t);
  // the settings the test could not play, in the dashboard's words
  const left = (t.result?.not_simulated ?? []).map((k) => caps.fields.find((f) => f.key === k)).filter((f) => !!f).map((f) => label(f!));
  return (
    <section className="cp-test-res" aria-label="Test on past prices" data-state={t.state}>
      <span className="cp-test-ic" aria-hidden="true"><Icon d={ICON.trend} size={19} /></span>
      <div className="cp-row-name">
        <div role="status"><b>{w.head}</b>{w.lines.map((l) => <p key={l} className="muted cp-sent">{l}</p>)}</div>
        {left.length > 0 && <p className="muted cp-sent">Not part of the test: {left.join(", ")}.</p>}
        {now.isError && <p className="cp-err" role="alert">{said(now.error, `The test was not sent: ${(now.error as Error).message}`)}</p>}
        {t.state === "not_tested" && <button type="button" disabled={now.isPending} onClick={() => now.mutate()}>{now.isPending ? "Sending…" : "Test it"}</button>}
      </div>
    </section>
  );
}
