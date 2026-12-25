// "Test it on past prices": the setting, what a test said, and "Test it" (kb_profile_trials / kb_profile_test_now).
// It never blocks anything, and its words never say "passed". No DOM; PastTest.tsx and the phone app draw it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Capabilities, ProfileTrial, Settings } from "./contract";
import { label } from "./model";
import { profilesRpc } from "./profilesRpc";
import { couldNot, writeFailed } from "../../lib/errorwords";
import { said } from "../../lib/writes";

export const TEST_KEY = "test_on_past_prices";
export const trialsKey = (id: number) => ["profiles", "trials", id] as const;
/** #2051: the Mac takes the queue once each weekday (New York), at most this many (ops/runner/queue.yaml, profile-trials-<weekday>). */
const TESTS_A_DAY = 3;
const CAN_RUN = "You can still run it on paper.";
const LUCK = "One look at the past. It can be luck.";

/** R2-QUANT-3: a test of chosen sectors drops each stock without a known sector (`profile_trials.py`), today's members too. */
const NO_SECTOR = "Stocks whose sector is not known in the past data are left out of the test.";
/** That line for these settings, or null: only with chosen sectors. `t`: a test that ran and left none out, or could not run, has none. */
export const sectorNote = (eff: Settings, t?: ProfileTrial): string | null =>
  eff.universe === "sectors" && t?.state !== "could_not_run" && t?.result?.stocks_without_a_sector_left_out !== 0 ? NO_SECTOR : null;

/** The server knows the setting: older ones have no such test to switch. */
export const hasTest = (caps: Capabilities) => caps.fields.some((f) => f.key === TEST_KEY);
export const testOn = (caps: Capabilities, eff: Settings) => hasTest(caps) && eff[TEST_KEY] !== false;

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

export function usePastTest(caps: Capabilities, id: number, version: number, eff: Settings) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: trialsKey(id), queryFn: () => profilesRpc.trials(id), enabled: hasTest(caps), retry: false,
    refetchInterval: (x) => (x.state.data?.some((t) => t.state === "waiting" || t.state === "running") ? 30_000 : false) });
  const now = useMutation({ mutationFn: () => profilesRpc.testNow(id, version), onSettled: () => qc.invalidateQueries({ queryKey: trialsKey(id) }) });
  const t = q.data?.find((x) => x.version === version);
  if (!t) return null;
  const w = testWords(t);
  // the settings the test could not play, in the dashboard's words
  const left = (t.result?.not_simulated ?? []).map((k) => caps.fields.find((f) => f.key === k)).filter((f) => !!f).map((f) => label(f!));
  return { state: t.state, ...w, sectors: sectorNote(eff, t), left: left.length ? `Not part of the test: ${left.join(", ")}.` : null, canAsk: t.state === "not_tested", busy: now.isPending, ask: () => now.mutate(),
    error: now.isError ? said(now.error, writeFailed(now.error, couldNot("The test was not sent", now.error))) : null };
}
/** What the test's money did beside the same amount in the S&P 500: the test's own series, null without one (0120). */
export function useTestCurve(caps: Capabilities, id: number, version: number) {
  const q = useQuery({ queryKey: trialsKey(id), queryFn: () => profilesRpc.trials(id), enabled: hasTest(caps), retry: false });
  const c = q.data?.find((t) => t.version === version)?.result?.curve;
  return c && c.length > 2 ? c.map((x) => ({ d: x.date, rule: x.rule, spy: x.spy_same_amount })) : null;
}
export const CURVE_TITLE = "The test, month by month";
export const TEST_SWITCH = { name: "Test it on past prices", text: "Your Mac tries this setup once on past prices. You can start without it, and also if it does not pass.", ask: "Test it", busy: "Sending…" } as const;
