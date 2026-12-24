// W6-3 (#1577) and B6-1 (#1517): the Safety page's "Last-resort stop" from what the dead-man can really do.
// Before, its dot and "Ready" came from kb_health's `deadman.armed` alone, which only meant "two secrets with the right
// names exist in Vault": a disabled schedule, a failing run or a refused paper key still showed a green "Ready".
// Now: migration 0093's `kb_deadman_state()` when it is applied (the keys proven with the broker, both schedules active,
// a successful run in the last 10 minutes), and until then the same rule from kb_health with the keys unproven.
import type { Health } from "./api";
import { ageS } from "./derive";
import { serverNow } from "./serverclock";

/** public.kb_deadman_state() (migration 0093). */
export interface DeadmanState {
  ready: boolean;
  problems: string[];
  keys: { verdict: "ok" | "refused" | "unproven" | "pending" | "no keys" | string; msg?: string; ts?: string | null;
    ok_ts?: string | null; status_code?: number | null };
  jobs: { job: string; schedule: string; active: boolean }[];
  active_jobs: number;
  expected_jobs: number;
  runs: { job?: string; status: string; message: string; start: string }[];
}

/** The two pg_cron jobs a working dead-man has (0057), by the end of their names (the schema's prefix is no display
 *  text): the acting tick and the alarm-only tick, with how the sheet names them. */
export const DEADMAN_JOBS = [{ suffix: "_deadman", what: "acting" }, { suffix: "_deadman_watch", what: "alarm" }] as const;
/** The newest run of either job must be this recent (both run every minute, the watch job at all hours). */
export const DEADMAN_RUN_MAX_AGE_S = 10 * 60;

export interface DeadmanCheck { ok: boolean; line: string; keys: string; problems: string[];
  last: { status: string; start: string } | undefined }

const KEYS_TEXT: Record<string, string> = {
  ok: "yes, accepted by the broker",
  refused: "no: the broker refused them",
  unproven: "not confirmed by the broker",
  pending: "being checked with the broker",
  "no keys": "no: not in Vault",
};

/** #1933: kb_deadman_state's answer as the page reads it, checked once. An answer of another shape is an error of this
 *  row's own question (the row then says "being checked", never "Ready"), so it can't take the page with Pause and Sell
 *  everything down. */
export function readDeadmanState(s: DeadmanState | null): DeadmanState | null {
  if (s !== null && !(Array.isArray(s.problems) && Array.isArray(s.runs) && Array.isArray(s.jobs) && s.keys)) throw new Error("kb_deadman_state: unexpected answer");
  return s;
}

/** The row's dot, its line and the problems in words. `time` formats the last run's time for the line. `state`: kb_deadman_state's answer; `null` while migration 0093
 *  is not applied (the function does not exist); `undefined` while it loads. */
export function deadmanCheck(d: Health["deadman"], state: DeadmanState | null | undefined,
  time: (iso: string) => string = (iso) => iso, now: number = serverNow()): DeadmanCheck {
  const last = (state?.runs ?? d.runs)[0];
  const lastText = last ? `last check ${time(last.start)}` : "";
  let problems: string[];
  let keys: string;
  if (state) {
    problems = [...state.problems];
    keys = KEYS_TEXT[state.keys.verdict] ?? state.keys.verdict;
  } else {
    problems = [];
    if (!d.armed) problems.push("no paper keys stored");
    else problems.push(state === null ? "its paper keys are not checked with the broker (migration 0093 not applied)"
      : "its paper keys are being checked with the broker");
    for (const j of DEADMAN_JOBS) {
      if (!d.jobs.some((x) => x.job.endsWith(j.suffix) && x.active)) problems.push(`its ${j.what} schedule is off or missing`);
    }
    if (!last) problems.push("it has not run yet");
    else if (last.status !== "succeeded") problems.push(`its last run ${last.status || "has no status"}`);
    else if (ageS(last.start, now) > DEADMAN_RUN_MAX_AGE_S) problems.push("it has not run in the last 10 minutes");
    keys = !d.armed ? KEYS_TEXT["no keys"] : state === null ? "in Vault, not checked with the broker" : KEYS_TEXT.pending;
  }
  const ok = problems.length === 0 && (state ? state.ready : false);
  return { ok, problems, keys, last, line: ok ? (lastText ? `Ready · ${lastText}` : "Ready") : `Not ready · ${problems[0] ?? "unknown"}` };
}
