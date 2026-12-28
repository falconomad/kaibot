// S7-10 (#1650): one answer to "at how far below its peak does this run end?", used by Home's "Below peak" meter, Home's
// chart, Results, Rule and Settings. Before, the meter fell back to the retired day rules' intraday line (8% at Balanced),
// the chart and Results to the experiment's line and Rule to the level's book line, so one run could show three numbers.
// The order: the engine's own book line (heartbeat multi_day.book_line, the figure that acts), then the experiment row
// the engine sends for the run's level (retire_drawdown_pct), then the level's mirror of config/profiles.yaml
// (lib/model BOOK_LEVELS). Never the retired day rules' run drawdown (LEVELS[...].runDd).
import { type Experiment, engineDetail, experimentsFrom, multiDayFrom, runExperiments } from "./experiment";
import type { Heartbeat, Level, Run } from "./api";
import { type Limits, levelPlan, runLimits } from "./derive";
import { BOOK_LEVELS, LEVELS } from "./model";
import { type BookLine, bookLine } from "./bookline";

export interface EndLine {
  pct: number;
  /** book: the engine's figure for this run; experiment: the engine's rule line at the level; level: the app's copy */
  source: "book" | "experiment" | "level";
  /** the engine's book line when it sent one (its drawdown and whether the run ended) */
  line: BookLine | null;
}

/** `detail`: the engine heartbeat's detail. `level`: the level the run is at now (defaults to the run's own). */
export function runEndLine(detail: unknown, run: { id: number; level?: Level | null; kind?: string }, level?: Level | null,
  exps?: Experiment[]): EndLine | null {
  const line = run.kind === undefined || run.kind === "paper" ? bookLine(multiDayFrom(detail)?.raw, run.id) : null;
  if (line && Number.isFinite(line.endPct) && line.endPct > 0) return { pct: line.endPct, source: "book", line };
  const lv = level ?? run.level ?? null;
  const list = exps ?? experimentsFrom(detail);
  const e = (lv ? list.find((x) => x.level === lv) : null) ?? (lv ? null : list[0]) ?? null;
  if (e?.retirePct != null && Number.isFinite(e.retirePct) && e.retirePct > 0) return { pct: e.retirePct, source: "experiment", line };
  if (lv && BOOK_LEVELS[lv]) return { pct: BOOK_LEVELS[lv].endPct, source: "level", line };
  return null;
}

/** The same from the overview: the engine heartbeat's detail and the level the run is at today (its level segments). */
export function runEnd(overview: { heartbeat?: { process: string; detail?: unknown }[]; segments?: { level: Level; from_session: string }[] } | null | undefined,
  run: Run): EndLine | null {
  const detail = overview?.heartbeat?.find((h) => h.process === "engine")?.detail ?? null;
  return runEndLine(detail, run, levelPlan(run, overview?.segments).current ?? run.level,
    runExperiments(run, overview?.heartbeat as Heartbeat[] | undefined)); // R58-WEB-1: the check-in's limits are not an ended run's
}

/** R11-APP-2: the day's loss, in percent, at which the engine stops buying in this run (its check-in, multi_day.limits.daily_stop): a
 *  Custom profile's own, or null when that is switched off. Undefined when the engine does not say it: then the level's holds. */
function dayStop(overview: Parameters<typeof runEnd>[0], run: Run): number | null | undefined {
  const md = multiDayFrom(engineDetail(overview?.heartbeat as Heartbeat[] | undefined))?.raw as { limits?: { daily_stop?: unknown } | null; book_line?: { run_id?: unknown } | null } | undefined;
  const v = md?.limits?.daily_stop, of = md?.book_line?.run_id;
  return typeof of === "number" && of !== run.id ? undefined : v === null || (typeof v === "number" && v > 0) ? v : undefined;
}

/** Home's "Below peak" meter and the risk strip: the engine's book line when it sent one, else the pot's fall from its
 *  peak (`dd`, from the dashboard's own curve) against the same end line. Null without a level or an end line. */
export function meterLimits(overview: Parameters<typeof runEnd>[0], run: Run, dd: number): Limits | null {
  const at = run.level ? LEVELS[run.level] : null, own = dayStop(overview, run);
  const lv = at && { stop: own === undefined ? at.stop : own, runDd: at.runDd };
  const end = runEnd(overview, run);
  // R18-APP-2: after a restart the check-in of a run whose book ended has no book line, only the word that it ended
  return runLimits(lv, end?.line ?? (end ? { drawdownPct: dd, endPct: end.pct, ended: bookOver(overview, run.id) } : null), dd);
}

/** The check-in's word that the book of run `id` has ended (`multi_day.book`). */
function bookOver(overview: Parameters<typeof runEnd>[0], id: number): boolean {
  const d = engineDetail(overview?.heartbeat as Heartbeat[] | undefined) as { run_id?: unknown } | null;
  return multiDayFrom(d)?.bookEnded === true && (d?.run_id ?? id) === id;
}
/** R5-APP-2: the engine's word that this run reached its end line. The run then goes on without buying, so `status` does not say it. */
export function runOver(overview: { heartbeat?: Heartbeat[] } | null | undefined, id: number | null): boolean {
  return id !== null && (bookOver(overview, id) || bookLine(multiDayFrom(engineDetail(overview?.heartbeat))?.raw, id)?.ended === true);
}
