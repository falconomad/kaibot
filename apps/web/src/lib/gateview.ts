// S41 go/no-go rows. Split from derive.ts so the first load stays small.
import type { GateOverall, GateStrategy } from "./api";

// ---------- S41 go/no-go ----------
export type GateRowState = "pass" | "fail" | "unknown" | "provisional" | "pending";
const GATE_ROWS: { key: string; label: string; fmt: (v: number) => string; lim: (l: number) => string }[] = [
  { key: "trades", label: "Trades on frozen code", fmt: (v) => v.toLocaleString("en-US"), lim: (l) => `≥ ${l}` },
  { key: "months", label: "Months of forward paper", fmt: (v) => v.toFixed(1), lim: (l) => `≥ ${l}` },
  { key: "t_stat", label: "Expectancy after costs (t-stat)", fmt: (v) => v.toFixed(2), lim: (l) => `> ${l}` },
  { key: "deflated_sharpe", label: "Deflated Sharpe (probability)", fmt: (v) => v.toFixed(2), lim: (l) => `> ${l}` },
  { key: "random_pct", label: "Beats random entries (percentile)", fmt: (v) => `${v.toFixed(1)}%`, lim: (l) => `≥ ${l}%` },
  { key: "sharpe_vs_spy", label: "Sharpe vs SPY (annualised)", fmt: (v) => v.toFixed(2), lim: (l) => `> SPY ${l.toFixed(2)}` },
  { key: "drawdown", label: "Furthest below peak", fmt: (v) => `${(v * 100).toFixed(1)}%`, lim: (l) => `≤ ${(l * 100).toFixed(0)}%` },
];

/** Rows for one strategy. Below the bar's sample size a met row is never shown as a pass ("can only kill"). */
export function gateRows(st: GateStrategy): { key: string; label: string; value: string; limit: string; state: GateRowState }[] {
  const provisional = st.status === "provisional" || st.status === "kill";
  return GATE_ROWS.map((r) => {
    const c = st.criteria[r.key];
    const value = c?.value == null ? "—" : r.fmt(Number(c.value));
    const limit = c?.limit == null ? "—" : r.lim(Number(c.limit));
    let state: GateRowState = c?.met == null ? "unknown" : c.met ? "pass" : "fail";
    if (provisional && state === "pass" && r.key !== "drawdown") state = "provisional";
    if (st.status === "provisional" && state === "fail") state = "pending"; // not enough data yet: slate, not red
    return { key: r.key, label: r.label, value, limit, state };
  });
}

// #1339 (UI-15): the verdicts in plain words, never the test's own vocabulary ("can only kill", "Keep collecting")
export function gateStatusText(s: GateStrategy["status"]): { label: string; tone: "pass" | "fail" | "warn" | "muted" } {
  switch (s) {
    case "pass": return { label: "Passed", tone: "pass" };
    case "kill": return { label: "Failed", tone: "fail" };
    case "fail": return { label: "Not yet", tone: "warn" };
    default: return { label: "Too early to pass. It can only fail.", tone: "muted" };
  }
}

export function gateOverallText(o: GateOverall | undefined): string {
  if (o === "discuss") return "A rule passed the pass mark set in its written test plan. That opens a written discussion about real money. Nothing switches automatically.";
  if (o === "kill") return "Every rule on paper failed one of its tests. Stop or redesign it before collecting more weeks.";
  return "No rule has passed the pass mark for real money yet.";
}

/** Audit 4, W4-06 (#1220): the gate counts on the current code only (`frozen_since`), so its session count starts again
 *  at every release (2 sessions on 11 Dec, three weeks into the run). Across releases, from what the engine already
 *  journals: the run's closed sessions (kb_overview `daily`), the reports the gate wrote (`history`, newest 60) and
 *  how many code versions they were written under. Null without a report. */
export interface AcrossReleases { sessions: number; since: string | null; releases: number; current: number | null; frozenSince: string | null }
export function acrossReleases(daily: readonly { session: string }[], history: readonly { fingerprint: string; session: string }[],
  latest: { fingerprint: string; report: { frozen_since: string | null; strategies: Record<string, { sessions: number }> } } | null): AcrossReleases | null {
  if (!latest) return null;
  // the run's closes, and the sessions the gate wrote a report for (a close the overview no longer lists still counts)
  const sessions = new Set([...daily, ...history].map((d) => d.session.slice(0, 10)).filter(Boolean));
  const since = [...sessions].sort()[0] ?? null;
  const releases = new Set([...history.map((h) => h.fingerprint), latest.fingerprint].filter(Boolean)).size;
  const cur = Object.values(latest.report.strategies ?? {}).map((s) => s.sessions).filter((n) => Number.isFinite(n));
  return { sessions: sessions.size, since, releases, current: cur.length ? Math.max(...cur) : null, frozenSince: latest.report.frozen_since };
}
