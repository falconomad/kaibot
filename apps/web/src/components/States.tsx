// Shared loading, error and empty states, so every page says the same thing the same way.
// Error: role="alert", a plain sentence, the server's message as detail, and a Retry button when the query can retry.
// Empty: a plain sentence with what to expect next. Loading: the shaped skeleton (role="status").
import type { ReactNode } from "react";
import { EXPERIMENT_LABEL, STATUS_TAG, TEST_PHASE, RETIRED_TEXT, ruleName, ruleStatus, ruleStatusText } from "../lib/explain";
import { Skeleton } from "./Skeleton";
import { experimentView, type Experiment } from "../lib/experiment";
import { ExperimentBadge, Whole } from "./Experiment";
import { DB_DOWN, DB_DOWN_WHY, dbUnreachable } from "../lib/ownernotes";
import { NAME } from "../brand/brand";

export const Loading = Skeleton;

const noConnection = (e: unknown) => /failed to fetch|load failed|fetch failed|networkerror|network request failed/i.test(message(e));
const message = (e: unknown) => (e instanceof Error ? e.message : typeof e === "string" ? e : "unknown error");

export function ErrorState({ what, error, retry, compact }: { what: string; error: unknown; retry?: () => void; compact?: boolean }) {
  const offline = typeof navigator !== "undefined" && navigator.onLine === false;
  // N9 (ui_after_engine_v3, #724): the database out of reach is its own state, never read as a dead engine
  const db = !offline && dbUnreachable(error);
  // #1336 d: a statement timeout reached the database, which was slow: it is not "can't reach"
  const slow = db && /statement timeout|canceling statement/i.test(message(error));
  const body = (
    <div className="state state-error" role="alert" data-state={db ? "db-unreachable" : undefined}>
      <b>{slow ? `${NAME}'s database is slow to answer.` : db ? `${DB_DOWN}.` : `${what} couldn't load.`}</b>{" "}
      <span className="muted">{offline ? "You seem to be offline. Nothing in the engine changed." : db ? `${what} couldn't load. ${DB_DOWN_WHY}`
        : "The server didn't answer as expected. Nothing in the engine changed."}</span>
      {/* W4-14 (#1267): offline, or a request that never reached a server, the browser's own words ("TypeError: Failed to
          fetch") say nothing more than the line above */}
      {/* #1336 d: the server's own sentence behind "Details", smaller than the explanation */}
      {!offline && !noConnection(error) && <details className="state-detail"><summary>Details</summary><span className="muted num">{message(error)}</span></details>}
      {retry && <span><button type="button" onClick={retry}>Try again</button></span>}
    </div>
  );
  return compact ? body : <section className="card">{body}</section>;
}

/** S7-13 (#1679): an empty list says what it is, what happens next and when (`next`: lib/nextaction's sentence, with
 *  its real time), and offers one way on (`action`, a link). A small mark beside it, so it reads as a state of the page
 *  and not as a stray grey line. */
export function Empty({ children, action, next }: { children: ReactNode; action?: ReactNode; next?: string | null }) {
  return (
    <div className="state state-empty">
      <span className="empty-mark" aria-hidden="true">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 13 H8 L10 16 H14 L16 13 H20 M4 13 L6.5 6 H17.5 L20 13 V19 H4 Z" /></svg>
      </span>
      <p className="muted" style={{ margin: 0 }}>{children}</p>
      {next && <p className="empty-next" style={{ margin: 0 }}>{next}</p>}
      {action}
    </div>
  );
}

/** Engine v3 test phase: one sentence and the plan (Live, Report). */
export function TestPhaseBanner() {
  return (
    <div className="banner" role="note" aria-label="Paper only">
      {TEST_PHASE.text} <a href={TEST_PHASE.url} target="_blank" rel="noopener noreferrer">{TEST_PHASE.link}<span className="sr-only"> (opens in a new tab)</span></a>
    </div>
  );
}

/** A plain word for an engine code. The code itself is never shown, not even in a tooltip (a screen reader reads a
 *  title aloud): content guide section 8, #1370. It stays in the Technical details fold on Safety. */
export function Code({ text }: { text: string; code?: string | null }) {
  return <>{text}</>;
}

/** A rule's plain name, with "retired, switched off" (or "test only") as a tag when it applies. A rule the engine
 *  runs as a paper experiment (#210) carries the experiment badge instead (with its cap and stop line if `limits`). */
/** `plain`: the experiment's label as words, not as the badge that opens a sheet. For a name that already sits inside a
 *  control (an accordion's summary): a button inside a control cannot be reached by keyboard or screen reader (#327). */
export function RuleName({ code, tag = true, exp, limits, plain }: { code: string; tag?: boolean; exp?: Experiment | null; limits?: boolean; plain?: boolean }) {
  const st = ruleStatus(code), txt = ruleStatusText(code);
  // An experiment keeps its badge without the heartbeat's label row (market closed, older engine), only without limits.
  const e = exp ?? (st === "experiment" ? { strategy: code, label: EXPERIMENT_LABEL, evidence: "failed_gate_b", experiment: true,
    realMoney: false, level: null, capPct: null, retirePct: null } : null);
  return (
    <span>{ruleName(code)}
      {tag && e && (plain ? <> <span className="tag exp-tag"><Whole text={experimentView(e).text} /></span></> : <> <ExperimentBadge e={e} limits={limits} /></>)}
      {tag && !e && txt && st && <> <span className={`tag ${STATUS_TAG[st]}`}>{st === "retired" ? RETIRED_TEXT : txt}</span></>}
    </span>
  );
}
