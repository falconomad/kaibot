// Pure helpers for the M2 screens. No React, no network: unit-tested in derive.test.ts.
// Home and the shell load this module in the first chunk, so it stays small: the agent room (roomview.ts), the
// go/no-go rows (gateview.ts) and the M5 estimator (estimator.ts) live in their own modules, loaded with their pages.
import { PAUSED_OR_ON } from "./pausewords";
import type { AttributionGroup, Evidence, Halt, Level, Overview, Report, Run, Scan } from "./api";
import { serverNow } from "./serverclock"; // #886 (W-12): heartbeat ages on the database's clock
import { BAR, LEVELS } from "./model";
import { experimentHaltText, haltTone, holdsNothing, retirementUndone } from "./experiment";
import { ruleName } from "./rulenames";
import { NAME } from "../brand/brand";
import { accountHolds, accountUnread } from "./accountread";

export const etToday = (d = new Date()) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(d);

/** S29: how far along the evidence is, and what the confidence interval says. Never overstates. */
export function evidenceVerdict(e: Evidence | undefined): { frac: number; text: string; tone: "flat" | "gain" | "loss" } {
  if (!e || e.n === 0) return { frac: 0, text: "No closed trades yet.", tone: "flat" };
  const frac = Math.min(1, e.n / BAR.trades);
  if (e.n < 30 || e.ci_lo === null || e.ci_hi === null)
    return { frac, text: `${e.n} trades: too few to say anything yet (need ≥ 30 for an interval).`, tone: "flat" };
  const ci = `95% interval for the average trade: ${fmtR(e.ci_lo)} to ${fmtR(e.ci_hi)}`;
  // W-8 (#885): no fixed trade count here: whether a rule may trade real money is the engine's go / no-go (Gate page)
  if (e.ci_lo > 0) return { frac, text: `${ci}. Above zero so far; that alone lets no rule trade real money (see Rule › Evidence).`, tone: "gain" };
  if (e.ci_hi < 0) return { frac, text: `${ci}. Below zero: the strategy is losing money after costs.`, tone: "loss" };
  return { frac, text: `${ci}. It includes zero: no evidence of an edge yet.`, tone: "flat" };
}

export const fmtR = (r: number | null | undefined) =>
  r === null || r === undefined || Number.isNaN(r) ? "—" : (r >= 0 ? "+" : "−") + Math.abs(r).toFixed(2) + "R";

/** S28: one status for the risk strip. Red when any limit or safety halt is in force; amber when the paper experiment
 *  ended as planned (#210). */
export type Severity = "ok" | "warn" | "breach";
/** W4-02 (#1185): the limits the meters and the risk strip measure against. For the live multi-day book the run's
 *  end is the engine's own book line (heartbeat multi_day.book_line: drawdown from the marked-to-market peak, the
 *  book's end line); the level's run drawdown (12% at Hunter) is measured by the engine without the book's P&L
 *  (core._risk_halts, intraday equity) and does not act on it. The daily stop does act: the day's marked-to-market
 *  change, the book's included, at -max_daily_loss_pct blocks new buys (the book keeps its holdings). R11-APP-2: a Custom profile can set
 *  its own or none; lib/endline meterLimits gives the one the engine uses. */
export interface Limits { dayStop: number | null; runDd: number; dd: number; book: boolean; /** the engine's word that the line was reached */ over?: boolean }
export function runLimits(lv: { stop: number | null; runDd: number } | null, line: { drawdownPct: number; endPct: number; ended?: boolean } | null,
  ddRealised: number): Limits | null {
  if (line) return { dayStop: lv?.stop ?? null, runDd: line.endPct, dd: line.drawdownPct, book: true, over: line.ended || undefined };
  return lv ? { dayStop: lv.stop, runDd: lv.runDd, dd: ddRealised, book: false } : null;
}

export function riskStatus(run: Run, o: Overview | undefined, dayPct: number, ddPct: number, now = serverNow(),
  limits?: Limits | null, events?: Parameters<typeof accountUnread>[1]): { severity: Severity; items: string[]; red: string[] } {
  const items: string[] = [];
  /** v4 (Product, 16 Nov 2026): the red kinds a phone shows on every page: a limit or safety halt in force, the run
   *  ended, the daily stop, the watchdog or dead-man acting. Amber and info states are not in it. */
  const red: string[] = [];
  let severity: Severity = "ok";
  const add = (text: string, s: Severity, isRed = s === "breach") => {
    items.push(text);
    if (isRed) red.push(text);
    if (s === "breach" || (s === "warn" && severity === "ok")) severity = s;
  };
  const lv = run.level ? LEVELS[run.level] : null;
  const beat = o?.heartbeat.find((h) => h.process === "engine");
  const detail = (beat?.detail ?? {}) as { halted?: boolean; account_clean?: boolean; trading_state?: unknown; multi_day?: { retired?: unknown } | null };
  if (run.status === "paused") add(run.unsure ? PAUSED_OR_ON : "Buying paused", "warn");
  // W8-13 (audit 8): the engine's own word that no order may leave says more than "halted buying"
  if (detail.halted) add(detail.trading_state === "halted" ? `${NAME} can send no order now, not even a sale` : `${NAME} halted buying for today`, "breach");
  if (accountUnread(detail, events)) add("The paper account can't be read: no new buys until it can", "warn");
  else if (detail.account_clean === false) add(`Paper account has positions or orders ${NAME} didn't place`, "breach");
  const held = accountHolds(detail);
  if (held) add(held, "warn");
  // A watchdog halt is over once the engine is back: a fresh heartbeat newer than the halt.
  const fresh = !!beat?.ts && ageS(beat.ts, now) < 120;
  // #210: the experiment's planned end (book stop line, retirement) is amber, never a red breach; a re-enabling is
  // good news and not a halt at all, and it undoes an earlier retirement of the same rule.
  const halts = o?.halts_today ?? [];
  for (const h of halts.filter((x) => !(fresh && haltResolved(x, beat?.ts)) && !retirementUndone(x, halts))) {
    const t = haltTone(h.kind);
    if (t === "info") continue;
    add(haltText(h), t === "breach" ? "breach" : "warn", t === "breach" || (t === "note" && !holdsNothing(h.kind)));
  }
  const lim = limits === undefined ? runLimits(lv, null, ddPct) : limits;
  const stop = lim?.dayStop ?? null;
  if (stop !== null && dayPct <= -stop) add(`Daily stop reached (−${stop}%)`, "breach");
  else if (stop !== null && dayPct < 0 && -dayPct >= 0.8 * stop) add("Close to the daily stop", "warn");
  // W4-02: the book's own end line is the engine's to act on (it closes the book and says so in a halt); the strip
  // warns as it nears and does not claim a breach of a line the engine has not reported reached
  if (lim?.over) add(`The pot passed its end line (${lim.runDd}% below its peak): ${NAME} buys ${detail.multi_day?.retired ? "nothing more in this run" : "again only in a new run"}`, "warn"); // R5-APP-2; a retired rule buys in no run
  else if (lim?.book) { if (lim.dd >= 0.8 * lim.runDd) add(`Close to the pot's end line (${lim.runDd}% below its peak)`, "warn"); }
  else if (lim && lim.dd >= lim.runDd) add(`The pot fell ${lim.runDd}% below its peak: the run ends`, "breach");
  else if (lim && lim.dd >= 0.8 * lim.runDd) add(`Close to the run's end line (${lim.runDd}% below its peak)`, "warn");
  return { severity, items: [...new Set(items)], red: [...new Set(red)] };
}

/** The run shown when you haven't picked one: the newest, except while the newest paper run is only scheduled. Then
 *  the last paper run that traded stays on screen (Home labels it "Last run (ended)" and shows the new run in a row)
 *  until the new run starts (stakeholder, 16 Nov 2026). `runs` is newest first, as kb_runs returns it. */
export function defaultRun<T extends Pick<Run, "kind" | "status" | "started_on">>(runs: T[]): T | undefined {
  const first = runs[0];
  if (!first || first.kind !== "paper" || first.status !== "scheduled") return first;
  return runs.find((r) => r.kind === "paper" && r.status !== "scheduled" && !!r.started_on) ?? first;
}

/** The run in progress: the one a command acts on, and names (lib/runname forRun), read as the engine reads it (store.py
 *  active_run; migration 0110 current_run_id): the newest paper run that is scheduled, running or paused. Safety is always
 *  about this one, whatever run the other pages show (W10-1). */
export function liveRun<T extends Pick<Run, "id" | "kind" | "status">>(runs: readonly T[]): T | undefined {
  return runs.reduce<T | undefined>((a, r) => (r.kind === "paper" && ["scheduled", "running", "paused"].includes(r.status) && (!a || r.id > a.id) ? r : a), undefined);
}

/** R8-APP-2: the run an address names ("?run=57", a notification's; "live": the one in progress). `id` is null for the run
 *  shown anyway, so that nothing is picked for it. Null: none named, or not in the list. */
export function runAsked<T extends Pick<Run, "id" | "kind" | "status" | "started_on">>(address: string, runs: T[]): { said: string; id: number | null } | null {
  const said = /[?&]run=(\w+)/.exec(address)?.[1], own = defaultRun(runs), r = said === "live" ? liveRun(runs) ?? own : runs.find((x) => x.id === Number(said));
  return said && r ? { said, id: r === own ? null : r.id } : null;
}

/** v4 (Product, 16 Nov 2026): a run that a limit ended is a red kind on the phone bar. A run you stopped, or one
 *  replaced by a new run, is not: nothing went wrong. The engine ends a run with status "ended" and the reason
 *  "drawdown N% from peak" (engine/core.py), or marks it "halted". */
export function runEndedRed(run: Pick<Run, "status" | "end_reason">): string[] {
  const why = (run.end_reason ?? "").trim();
  if (run.status === "halted") return [`Run ended by a limit${why ? `: ${why}` : ""}`];
  if (run.status === "ended" && /^drawdown\b/i.test(why)) return [`Run ended: ${why}`];
  return [];
}

export const HALT_TEXT: Record<string, string> = {
  // engine/core.py _risk_halts: buys are blocked and waiting buys cancelled; only trades of the retired day rule are sold
  daily_stop: "Daily stop: buying halted for today; the stop itself sells nothing",
  run_drawdown: "The pot fell to its end line below its peak: run ended",
  drift: "Positions differ from the broker: buying halted",
  engine_errors: `Repeated errors in ${NAME}: buying halted`,
  calendar_stale: "Event calendar out of date: buying halted",
  three_stops: "3 daily stops in ~10 sessions: run paused",
  watchdog: `${NAME} went quiet: the backup guard cancelled unfilled buys`,
  deadman: "The last-resort check ran before the close",
  losses: "3 losses in a row: 60-minute pause",
  config: "Rule settings refused: the level's defaults apply",
  llm_budget: "Monthly AI cost limit reached: no new buys",
  broker_rejects: "The broker rejected several orders in a row: buying halted",
  // the replicator's notes for the dashboard: trading is not affected (engine/__main__.report_conflicts)
  replica_conflict: `The dashboard's copy differs from ${NAME}'s record: trading goes on`,
  replica_poison: "The dashboard's copy lacks a record it refused: trading goes on",
};
export const haltText = (h: Halt) =>
  HALT_TEXT[h.kind] ?? experimentHaltText(h, ruleName) ?? `${h.kind.replace(/_/g, " ")}: ${h.reason}`;

/** A watchdog halt is resolved once the engine is back: a heartbeat newer than the halt, or a later
 *  `watchdog_recovered` event. The banner also asks for the heartbeat to be fresh (riskStatus); history only asks
 *  whether the engine came back after the halt. Other halt kinds are never "resolved" here. */
export function haltResolved(h: Halt, beatTs: string | null | undefined, recoveredTs: string[] = []): boolean {
  if (h.kind !== "watchdog") return false;
  const t = new Date(h.ts).getTime();
  if (Number.isNaN(t)) return false;
  const after = (iso: string | null | undefined) => !!iso && new Date(iso).getTime() > t;
  return after(beatTs) || recoveredTs.some(after);
}

/** S23: the level that applies today and any change already scheduled for a later session. A run that ended keeps the level
 *  it ended at: a change that was still to come never came (R9-APP-2). */
export function levelPlan(run: Run, segments: { level: Level; from_session: string }[] | undefined, today = etToday()) {
  const segs = [...(segments ?? [])].sort((a, b) => a.from_session.localeCompare(b.from_session));
  if (run.ended_on && run.ended_on < today) today = run.ended_on;
  const current = [...segs].reverse().find((s) => s.from_session <= today)?.level ?? run.level;
  const next = run.ended_on ? null : segs.filter((s) => s.from_session > today).at(-1) ?? null;
  return { current, next: next && next.level !== current ? next : null };
}

/** "Paper · Hunter · $10,000" for a run that started at Balanced: the engine writes a label once, at the start. The run's own
 *  `level` is the new one from the session the change applies, so whichever level the label names is replaced (R9-APP-2). */
export const labelNow = (run: Pick<Run, "label">, at: Level | null) =>
  (at && run.label ? run.label.replace(/· (Steady|Balanced|Hunter) ·/, `· ${LEVELS[at].name} ·`) : run.label);

/** S30: the day against SPY and cash, in percent of the day's starting pot. */
/** W4-01 (#1184): `potPct`, when given, is the pot's marked-to-market change (lib/reportday.dayResult); without it the
 *  realised P&L over the start, as before. */
/** W6-29 (#1599, with #1580): a missing SPY or cash figure is null, never 0%: its comparison is left out. */
export function dayVsBenchmarks(r: Report, potPctMarked?: number) {
  const start = r.start_equity ?? null;
  const pnl = r.day?.pnl ?? 0;
  const potPct = potPctMarked ?? (start ? (pnl / start) * 100 : 0);
  const known = (v: number | null | undefined) => (typeof v === "number" && Number.isFinite(v) ? v * 100 : null);
  const spyPct = known(r.day?.spy_ret), cashPct = known(r.day?.cash_ret);
  return { potPct, spyPct, cashPct, beatSpy: spyPct === null ? null : potPct > spyPct, beatCash: cashPct === null ? null : potPct > cashPct };
}

/** The day card's verdict: "ahead of the S&P 500 and cash", with a side whose figure is missing left out ("" when
 *  both are). */
export function dayVerdict(b: { beatSpy: boolean | null; beatCash: boolean | null }): string {
  const side = (beat: boolean | null, what: string) => (beat === null ? null : { beat, what });
  const parts = [side(b.beatSpy, "the S&P 500"), side(b.beatCash, "cash")].filter((x): x is { beat: boolean; what: string } => x !== null);
  if (!parts.length) return "";
  if (parts.length === 2 && parts[0].beat === parts[1].beat) return `${parts[0].beat ? "ahead of" : "behind"} the S&P 500 and cash`;
  return parts.map((p) => `${p.beat ? "ahead of" : "behind"} ${p.what}`).join(", ");
}

/** S31: losers first; flags explained in plain words. */
export const FLAG_TEXT = { kill: "Losing with ≥ 20 trades and t ≤ −2: consider switching it off",
  watch: "Losing on average over ≥ 10 trades: watch" } as const;
export function flagged(groups: AttributionGroup[]) {
  return groups.filter((g) => g.flag).sort((a, b) => (a.flag === b.flag ? a.pnl - b.pnl : a.flag === "kill" ? -1 : 1));
}
export const DIM_LABEL: Record<string, string> = {
  strategy: "Rule", exit_reason: "How it closed", hour_et: "Entry hour (ET)", weekday: "Weekday", symbol: "Stock",
};

/** Seconds since an ISO timestamp. */
export const ageS = (iso: string, now = serverNow()) => Math.max(0, (now - new Date(iso).getTime()) / 1000);

/** Plain-language summary of today's dip scan (engine heartbeat). Never claims a cause the counters don't show. */
export function scanSummary(sc: Scan | null | undefined, entries = 0): { headline: string; lines: string[] } {
  if (!sc) return { headline: "No scan yet today", lines: [`${NAME} reports its scan once the session has started.`] };
  const vetoed = Object.values(sc.vetoed ?? {}).reduce((a, b) => a + b, 0);
  const lines = [`${sc.bars} five-minute bars scanned, ${sc.checks.toLocaleString("en-US")} stock checks`];
  if (sc.regime_off) lines.push(`${sc.regime_off} bars skipped: market regime off (SPY weak or VIX > 35)`);
  for (const [why, n] of Object.entries(sc.vetoed ?? {}).sort((a, b) => b[1] - a[1])) lines.push(`${n} vetoed: ${why}`);
  if (sc.to_room) lines.push(`${sc.to_room} sent to the news check`);
  if (sc.near) lines.push(`${sc.near} near-misses (a rebound formed but the dip didn't qualify)`);
  const headline = sc.setups === 0
    ? (sc.bars === 0 ? "Waiting for the first 5-minute bar (09:40 ET)" : "No qualifying dip yet today")
    : `${sc.setups} candidate${sc.setups === 1 ? "" : "s"} found · ${vetoed} stopped · ${entries} bought`;
  return { headline, lines };
}

/** Clock time (ET) at which the 5-minute bar ending at session minute m completed: 09:30 + m + 1. */
export function sessionTime(m: number): string {
  const t = 9 * 60 + 30 + m + 1;
  return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
}
