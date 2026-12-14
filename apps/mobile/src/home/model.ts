// Home's figures, worked out exactly as the web's Home (apps/web/src/pages/Live.tsx) from the same kb_* answers and the
// same shared functions: the pot, the change all time and today, "the same amount in SPY", the next action, the chart's
// line and its Below peak values, and the experiment row. Pure, so the screen only lays it out and the tests read it.
//
// What the native Home does not have yet (M33 issues): the live prices between closes (the web's /api/marks function
// is same-origin; the app reads the engine's minute row and the closes), the status rows above the pot, the holdings.
import { BOOK_LEVELS, curve, stats } from "@kaibot/shared/model";
import { type Book, type SeriesPoint, mtmCurve } from "@kaibot/shared/book";
import { SAME_AMOUNT_NOTE, homeLine, potLive, vsSameText, vsSpyText } from "@kaibot/shared/marks";
import { etToday } from "@kaibot/shared/derive";
import { experimentTag, experimentsFrom, multiDayFrom, parseRetired, retiredText } from "@kaibot/shared/experiment";
import { ruleName, TEST_PHASE } from "@kaibot/shared/explain";
import { nextAction } from "@kaibot/shared/nextaction";
import { bookLine } from "@kaibot/shared/multiday";
import { belowPeak } from "@kaibot/shared/chart";
import { type EngineState, engineDetail } from "@kaibot/shared/engine";
import type { Curve } from "@kaibot/shared/model";
import type { Overview, Run } from "@kaibot/shared/types";

export interface ExperimentRow { tone: "exp" | "warn" | "info" | "neutral"; text: string; title: string; body: string }
export interface HomeModel {
  label: string; pot: number; allTime: number; day: { pnl: number; label: string } | null;
  vsSame: string | null; vsSpy: string; sameNote: string;
  next: string | null; curve: Curve[]; below: number[]; sameLine: boolean; endLine: number | null;
  experiment: ExperimentRow | null; ended: boolean; source: "live" | "engine" | "close" | "none";
}

const ACTIVE = ["scheduled", "running", "paused"];

export function homeModel(run: Run, overview: Overview, book: Book | undefined, series: SeriesPoint[] | undefined,
  engine: Pick<EngineState, "live" | "asleep" | "journal">, now = new Date()): HomeModel {
  const daily = overview.daily;
  const marked = (series ?? []).filter((p) => p.marked);
  const closes = marked.length ? mtmCurve(run.amount_usd, series!, daily) : curve(run.amount_usd, daily);
  const live = run.kind === "paper" ? potLive(run, overview, book, series, null, now) : null;
  const { curve: c, end, spyAt } = homeLine(closes, live, null, etToday(now), run.amount_usd, now.getTime());
  const s = stats(run.amount_usd, daily, []);
  const pot = end?.pot ?? live?.pot ?? run.amount_usd;
  const gain = live ? pot - run.amount_usd : s.netUsd;
  const vsSpy = gain - (end ? end.spy - run.amount_usd : 0);
  const same = end?.spyMatched;
  const vsSame = same !== undefined ? gain - (same - run.amount_usd) : null;
  const ended = run.kind === "paper" && !ACTIVE.includes(run.status);
  const detail = engineDetail(overview.heartbeat);
  const md = multiDayFrom(detail);
  const exps = experimentsFrom(detail);
  const runRule = exps.find((e) => e.level === run.level) ?? exps[0] ?? null;
  const beat = overview.heartbeat.find((h) => h.process === "engine");
  const next = nextAction({ run, detail: beat?.detail, engine, held: book?.positions.length ?? 0, now: now.getTime() });
  return {
    label: run.kind === "replay" ? "Pot at the end of the replay" : ended ? "Paper pot · run ended" : "Paper pot",
    pot, allTime: pot - run.amount_usd,
    day: live ? { pnl: live.dayPnl, label: live.dayLabel } : null,
    vsSame: vsSame !== null ? vsSameText(vsSame, spyAt) : null, vsSpy: vsSpyText(vsSpy, spyAt), sameNote: SAME_AMOUNT_NOTE,
    next, curve: c, below: belowPeak(c, run.amount_usd), sameLine: c.length > 0 && c.every((p) => p.spyMatched !== undefined),
    endLine: bookLine(md?.raw, run.id)?.endPct ?? runRule?.retirePct ?? (run.level ? BOOK_LEVELS[run.level].endPct : null),
    experiment: experimentRow(run, md, exps), ended,
    source: live?.fresh?.kind ?? "none",
  };
}

/** The experiment row of the web's HomeStatus (components/Home.tsx): replay, a retired rule, the running experiment,
 *  or the test phase. */
export function experimentRow(run: Run, md: ReturnType<typeof multiDayFrom>, exps: ReturnType<typeof experimentsFrom>): ExperimentRow | null {
  const running = exps.filter((e) => e.experiment);
  const retired = md?.rules.find((r) => r.retired) ?? null;
  if (run.kind === "replay")
    return { tone: "neutral", title: "Replay, not live trading", text: "Replay on past data, not live trading",
      body: "This run was played on past market data with the Balanced rules and the shadow cost model." };
  if (retired) {
    const r = parseRetired(retired.note ?? "");
    return { tone: "warn", title: ruleName(retired.rule), text: `Experiment ended: ${ruleName(retired.rule)} retired`,
      body: retiredText(ruleName(retired.rule), r.fellPct, r.session) };
  }
  if (running.length) return { tone: "exp", title: ruleName(running[0].strategy), text: experimentTag(running[0]), body: running[0].label };
  if (run.kind === "paper") return { tone: "info", title: "Test phase", text: "Test phase: paper only, testing the systems", body: TEST_PHASE.text };
  return null;
}
