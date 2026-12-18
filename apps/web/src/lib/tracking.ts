// #1363 / #1291: live against the replay of the same rule (kb_tracking, migration 0078), in plain words and as a
// line pair for the pot chart. Pure: unit-tested in tracking.test.ts. Every field is untrusted jsonb: parsed here.
// The numbers are the weekly tracking report's (src/kaibot/evaluation/tracking.py); nothing is computed here but the
// compounding of the session returns the report gives, to draw them.
import type { Curve } from "./model";
import { dateWord } from "./fmt";

export type TrackingVerdict = "no_data" | "not_judged" | "tracking" | "not_tracking";
export interface TrackingSession {
  session: string; live: number | null; replay: number | null; diffBp: number | null; madBp: number | null;
  segment: number; targetsMatch: boolean | null;
}
export interface Tracking {
  rule: string | null; computedAt: string | null; toleranceBp: number; rolling: number; breach: number;
  verdict: TrackingVerdict; reason: string; meanAbsBp: number | null; compared: number; newer: number;
  first: string | null; last: string | null; sessions: TrackingSession[];
}

/** After 8 days the page is old (#1241: the weekly report is late). */
export const STALE_DAYS = 8;
const VERDICTS: TrackingVerdict[] = ["no_data", "not_judged", "tracking", "not_tracking"];
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const n = (v: unknown) => { const x = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN; return Number.isFinite(x) ? x : null; };
const iso = (v: unknown) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v) ? v.slice(0, 10) : null);
const text = (v: unknown, max = 300) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);

/** kb_tracking's answer; null when the function is not in the database yet or the answer does not parse. */
export function parseTracking(raw: unknown): Tracking | null {
  const r = obj(raw);
  if (!r) return null;
  const verdict = VERDICTS.includes(r.verdict as TrackingVerdict) ? r.verdict as TrackingVerdict : "no_data";
  const sessions: TrackingSession[] = (Array.isArray(r.sessions) ? r.sessions : []).slice(0, 2000).flatMap((x) => {
    const s = obj(x); const d = iso(s?.session);
    if (!s || !d) return [];
    return [{ session: d, live: n(s.live_ret), replay: n(s.replay_ret), diffBp: n(s.diff_bp), madBp: n(s.mad_bp),
      segment: n(s.segment) ?? 1, targetsMatch: typeof s.targets_match === "boolean" ? s.targets_match : null }];
  }).sort((a, b) => a.session.localeCompare(b.session));
  return {
    rule: text(r.rule, 80), computedAt: typeof r.computed_at === "string" ? r.computed_at : null,
    toleranceBp: n(r.tolerance_bp) ?? 10, rolling: n(r.rolling_sessions) ?? 20, breach: n(r.breach_sessions) ?? 10,
    verdict, reason: text(r.reason) ?? "", meanAbsBp: n(r.mean_abs_bp), compared: n(r.compared) ?? 0,
    newer: n(r.newer_sessions) ?? 0, first: iso(r.first), last: iso(r.last), sessions,
  };
}

/** The compared sessions: both returns known. "Against the test" shows only when there is at least one. */
export const compared = (t: Tracking | null) => (t ? t.sessions.filter((s) => s.live !== null && s.replay !== null) : []);
export const hasTracking = (t: Tracking | null): t is Tracking => compared(t).length > 0;

/** Days since the report was written, by calendar date (UTC); null without a date. */
export function ageDays(t: Tracking, now: Date): number | null {
  const at = t.computedAt ? Date.parse(t.computedAt) : NaN;
  if (!Number.isFinite(at)) return null;
  return Math.max(0, Math.floor((Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()) - Date.UTC(
    new Date(at).getUTCFullYear(), new Date(at).getUTCMonth(), new Date(at).getUTCDate())) / 86_400_000));
}

/** The verdict in words, one sentence. */
export function verdictText(t: Tracking): string {
  switch (t.verdict) {
    case "tracking": return "Live trading is tracking the test.";
    case "not_tracking": return "Live trading is not tracking the test.";
    case "not_judged": return "Not judged yet.";
    default: return "No comparison yet.";
  }
}

/** The page's date and age: "From the report of Fri 4 Dec." plus a warning when it is older than 8 days. */
export function ageText(t: Tracking, now: Date): { text: string; stale: boolean } {
  const days = ageDays(t, now);
  const date = t.computedAt ? dateWord(t.computedAt.slice(0, 10), now) : null;
  const stale = days !== null && days > STALE_DAYS;
  const newer = t.newer > 0 ? ` ${t.newer} later session${t.newer === 1 ? "" : "s"} wait${t.newer === 1 ? "s" : ""} for the next weekly report.` : "";
  return { stale, text: `${date ? `From the report of ${date}` : "From the latest report"}${stale ? `, ${days} days old` : ""}.${newer}` };
}

/** S7-11 (#1651): a gap in basis points as a per cent a non-engineer reads: 52.4 bp -> "0.52%". */
export const bpPct = (bp: number) => `${(bp / 100).toFixed(2)}%`;
/** "Average gap 0.48% a day over 12 days (allowed: 0.10%)." */
export function gapText(t: Tracking): string | null {
  if (t.meanAbsBp === null) return null;
  return `Average gap ${bpPct(t.meanAbsBp)} a day over ${t.compared} trading day${t.compared === 1 ? "" : "s"} (allowed: ${bpPct(t.toleranceBp)}).`;
}

/** The two lines for the pot chart (#1291): the pot as the live sessions compound from `start`, and the same rule
 *  replayed, from the same start. A session not compared keeps both lines where they were. `band`: where the pot would
 *  be if every compared session differed from the replay by exactly the tolerance, below and above. */
export function trackingCurve(t: Tracking, start: number): { curve: Curve[]; band: { lo: number; hi: number }[] } {
  let live = start, rep = start, k = 0;
  const curve: Curve[] = [], band: { lo: number; hi: number }[] = [];
  const tol = t.toleranceBp / 1e4;
  for (const s of t.sessions) {
    if (s.live !== null && s.replay !== null) { live *= 1 + s.live; rep *= 1 + s.replay; k++; }
    curve.push({ session: s.session, pot: live, spy: rep });
    band.push({ lo: rep * (1 - tol) ** k, hi: rep * (1 + tol) ** k });
  }
  return { curve, band };
}

/** #1291: PotChart's `band` for `trackingCurve`'s band: the values it spans and its closed path (upper edge left to
 *  right, lower edge back); no path unless there is one point per curve point and at least two. */
export function bandShape(band: { lo: number; hi: number }[], points: number) {
  return {
    vals: band.flatMap((b) => [b.lo, b.hi]),
    path: (x: (i: number) => number, y: (v: number) => number) => band.length === points && points > 1
      ? band.map((b, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(b.hi).toFixed(1)}`).join("")
        + [...band].reverse().map((b, j) => `L${x(band.length - 1 - j).toFixed(1)},${y(b.lo).toFixed(1)}`).join("") + "Z"
      : "",
  };
}
