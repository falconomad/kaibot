// Safety's page as data: every check with its state, its words and its details, the weekly decision, the AI budget, the
// version, the halts and the log. The web's page (pages/Safety.tsx) and the phone app's draw exactly this, so a safety
// sentence exists once. Pure: the queries, the sheets and the look stay with each app.
import { NAME } from "../brand/brand";
import type { Health, Halt, LlmBudget, Run } from "./api";
import { caEvent } from "./corpactions";
import { type DeadmanState, deadmanCheck } from "./deadman";
import { ageS, haltResolved, haltText } from "./derive";
import { engineVersion } from "./engine";
import { type ShadowReview, shadowReviews } from "./shadowreview";
import { blockDetail } from "./blockdetail";
import { engineBlock } from "./entryblock";
import { engineWords } from "./enginewords";
import { EVENT_LABELS } from "./eventNames";
import { type Before, causeText } from "./eventcause";
import { holdsNothing, multiDayFrom } from "./experiment";
import { commandText, ruleName } from "./explain";
import { clock, dateEt, day } from "./fmt";
import { type RowState, type ShadowFailing, haltFeedFrom, haltFeedView, shadowFailing, shadowFailingText } from "./haltfeed";
import { clearedAt, clearedFrom, clockSkewText, commandEventText, dataLateText, haltClearedText, refusedPayloadText } from "./healthwords";
import { date, nextAction, obj, rhythmOf } from "./nextaction";
import { closeState, oneStock, reconLine, reconcileFrom, unreadIn } from "./reconcile";
import { budgetText } from "./roomview";
import { type Close, accountUnread, booksUnread } from "./accountread";
import { type CheckState, accountCheck, guardCheck, stopsCheck } from "./safetychecks";
import { type StopFacts, heldNames, holdingsLine } from "./stopfacts";
import { endLine } from "./stopwords";
import { decisionHead, decisionText } from "./nextdecision";

/** An age in words, for this page only (the dashboard shows no ages: stakeholder, 23 Nov 2026). Kept out of
 *  lib/derive.ts so it loads with this page, not with the first screen. */
export const ageText = (s: number) =>
  s < 120 ? `${Math.round(s)} s ago` : s < 7200 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;

export const PROC: Record<string, { name: string; what: string; staleS: number }> = {
  engine: { name: NAME, what: "trades the run: reads prices, decides after a close, sends its orders in the last minutes of a session", staleS: 90 },
  // third audit, W-2: since #120 the watchdog never sells a multi-day stock (engine/watchdog.py, engine/failsafe.py)
  watchdog: { name: "Backup guard", what: `separate process: if ${NAME} goes quiet it cancels unfilled buys, and puts an emergency stop only under stocks whose rule uses stop orders`, staleS: 60 },
};

/** #1334 c: a process's state in words ("market_closed" is "Market closed", as in the header); the code in the tooltip. */
const PROC_STATE: Record<string, string> = { trading: "Running", managing: "Running", market_closed: "Market closed", idle: "Idle", starting: "Starting",
  error: "Error, retrying", preparing: "Loading price history", waiting: "Waiting", stopped: "Stopped", check: "Checking",
  sending: "Sending orders", flattening: "Selling" };
export const procState = (v: unknown) => (typeof v !== "string" || !v ? "—"
  : PROC_STATE[v] ?? v.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));

/** What the two fail-safes do while the engine is silent (third audit, W-2: "flattens at 15:55 ET" and "closes every
 *  paper position" were the plan before #120). Since then neither sells a multi-day stock: they cancel unfilled buys,
 *  put an emergency stop order under a multi-day stock only when its rule was pre-registered with stop orders
 *  (failsafe.wants_stop, migration 0094, #1539; neither momentum rule was; 10% below the last price:
 *  engine/failsafe.py EMERGENCY_STOP_PCT, migration 0019) and sell day-trade shares only before the close. What they
 *  would do, not an order that exists now: whether a holding has a stop order is the book's to say (lib/stopfacts.ts). */
export const WATCHDOG_TEXT = `A separate process on the same Mac. If ${NAME} goes quiet while the market is open, it cancels buys that have not filled `
  + "and puts an emergency stop order, 10% below the last price, only under stocks whose rule was tested with stop orders (the rules here were not: they sell by their list). "
  + "5 minutes before the close it sells day-trade shares only. It does not sell the multi-day stocks.";
export const SAFETY_NET_TEXT = `If ${NAME} has not checked in for more than 3 minutes while the market is open, the database does the backup guard's job by itself, even if your Mac is off: `
  + "it cancels buys that have not filled and puts an emergency stop order only under stocks whose rule was tested with stop orders. "
  + "4 minutes before the close it sells day-trade shares only. It does not sell the multi-day stocks.";

// M10 1.22 (#447): generated from src/kaibot/engine/event_names.py (one registry of event names)
const EV: Record<string, string> = EVENT_LABELS;


export const STATE_TAG = { ok: ["allow", "ok"], rules_only: ["downgrade", "rules-only"], no_entries: ["veto", "no entries"] } as const;
export const usd = (v: number) => `$${v.toFixed(v < 10 ? 3 : 2)}`;


/** The engine's host on its row, whole ("kai-macbook.local"); only a very long one is cut, with an ellipsis, never
 *  silently mid-word (it was cut at 16 characters: "kai-macbook.loca"; mobile audit follow-up, 4 Dec 2026). */
export const shortHost = (h: unknown) => { const s = String(h ?? ""); return s.length > 24 ? `${s.slice(0, 23)}…` : s; };

export const KIND_TONE: Record<string, "blue" | "cyan" | "violet" | "mauve"> = { default: "blue", guided: "cyan", flexible: "violet", custom: "mauve" };

/** #1525: the trade-halt list's tile: green working, red after the alarm's time, amber unknown, grey when not in use. */
const FEED_WORD: Record<RowState, string> = { ok: "OK", problem: "Problem", unknown: "Not known", asleep: "Not in use" };

/** One event in plain words. Halts name their kind; commands say what was asked. */
export function eventText(e: Health["events"][number], labels: Record<string, string> = EV, before?: Before): string {
  if (e.type === "halt" && typeof e.payload?.kind === "string") return `${holdsNothing(e.payload.kind) ? "" : "Halt: "}${haltText({ kind: e.payload.kind, reason: String(e.payload.reason ?? ""), ts: e.ts })}`;
  // by what they carry (lib/healthwords.ts): why a halt ended, the clock's start and end, a command waiting or refused
  if (e.type === "halt_cleared") return haltClearedText(e.payload);
  if (e.type === "clock_skew") return clockSkewText(e.payload);
  // T9-1 (audit 8): written at every close with kaibo silent, also when nothing was sold (today's rule: never anything)
  if (e.type === "watchdog_flatten") {
    const closed = Array.isArray(e.payload?.closed) ? e.payload.closed.filter((x: unknown) => typeof x === "string") : null;
    if (closed) return closed.length ? `Backup guard sold ${closed.join(", ")}` : `${NAME} was silent at the close: the backup guard sold nothing`;
  }
  if (e.type === "preopen_shadow_failing") return shadowFailingText(e.payload);
  const cause = causeText(e, before); // R16-APP-2
  if (cause) return cause.text;
  const cmd = commandEventText(e.type, e.payload);
  if (cmd) return cmd;
  if (e.type.startsWith("command_")) return `You asked to ${commandText(e.type.slice("command_".length))}`;
  const refused = refusedPayloadText(e.type, e.payload) ?? dataLateText(e.type, e.payload);
  if (refused) return refused;
  const ca = caEvent(e); // #266 corporate actions (kb_health lists them once 0021 is applied)
  if (ca) return ca.head;
  return labels[e.type] ?? e.type.replace(/_/g, " ");
}

/** Payload detail: engine_start's code version and fingerprint have their own card, so only their short form shows here. */
export function eventDetail(p: Record<string, unknown>) {
  return Object.entries(p ?? {}).filter(([k, v]) => v !== null && typeof v !== "object" && k !== "kind").slice(0, 6)
    .map(([k, v]) => k === "fingerprint" ? `fingerprint: ${String(v).split(";")[0]}` : `${k.replace(/_/g, " ")}: ${String(v)}`).join(" · ");
}

/** One row of a check's details: a name, its value, and whether the value is a figure or in a gain or loss tone. */
export interface Kv { k: string; v: string; tone?: "gain" | "loss" | "warn"; num?: boolean }
export interface SafetyCheck { key: "engine" | "guard" | "deadman" | "account" | "stops" | "feed" | "books"; state: CheckState; name: string; line: string;
  /** another word for the state than the state's own */ word?: string; /** not reported in this minute (lib/safetychecks.ts busyBeat) */ busy?: boolean; /** the row's second line in the list, where its usual one is not true */ sub?: string;
  /** the sheet: its sentences, then its rows; "books" has its own form (ReconcileAccept) */ text: { t: string; muted?: boolean }[]; rows: Kv[] }

/** The engine chip's fields this page reads (the shell's engineChip). */
interface Chip { live: boolean; asleep: boolean; text: string; sub: string }

export function safetyView(o: { h: Health; dm: DeadmanState | null | undefined; run: Run; stops: StopFacts; chip: Chip & Record<string, unknown>; /** the page cannot know what kaibo does now (W9-3) */ lost?: boolean;
  /** the run's last comparison of a close (lib/shellstate.ts) */ close?: Close | null;
  /** the commands not carried out yet, as the status card has them (lib/safetypage.ts); without them the health answer's own */ pending?: readonly { kind: string }[] }) {
  const { h, run, stops, chip } = o, pending = o.pending ?? h.pending_commands;
  const engine = h.heartbeat.find((b) => b.process === "engine");
  const watchdog = h.heartbeat.find((b) => b.process === "watchdog");
  const beatTs = engine?.ts;
  const d = (engine?.detail ?? {}) as Record<string, unknown>;
  const quiet = chip.asleep && !chip.live;
  const mine = h.events.filter((e) => e.run_id === null || e.run_id === run.id);
  const dead = deadmanCheck(h.deadman, o.dm, clock);
  // W6-7 (#1581): ok / problem / not known / asleep, the engine's asleep rule for the backup guard too
  const guard = guardCheck({ beat: watchdog, ageS: watchdog ? ageS(watchdog.ts) : null, asleep: quiet, ageText: watchdog ? ageText(ageS(watchdog.ts)) : null, stateWord: procState });
  const account = accountCheck({ beat: engine, ageS: beatTs ? ageS(beatTs) : null, asleep: quiet, at: beatTs ? clock(beatTs) : null, events: h.events });
  const md = multiDayFrom(engine?.detail ?? null);
  // what the stocks held really have at the broker, from the book (never "4 of 4 have one" for a rule without stops)
  const stop = stopsCheck(stops);
  // #1525 (D6-4, A6-4): the trade-halt list's health (heartbeat `halts`) and a news check that keeps failing
  const feed = haltFeedFrom(engine?.detail);
  const feedView = feed ? haltFeedView(feed, chip.live, o.lost) : null;
  const own = reconcileFrom(engine?.detail), recon = closeState(own, o.close, h.events) ?? own;
  const checks: SafetyCheck[] = [
    // W-3: the row says whether the engine runs (the chip's word). The heartbeat's raw `state` ("trading" is the
    // retired intraday entry window, whatever blocks buys) stays in the sheet, as the engine's own word.
    { key: "engine", state: chip.live ? "ok" : chip.asleep ? "asleep" : "problem", name: NAME,
      line: !engine ? "never connected" : chip.asleep ? `${chip.text} · ${chip.sub}` : chip.text, text: [{ t: `${PROC.engine.what}.` }],
      rows: [{ k: "State", v: procState(d.state) }, ...(d.host ? [{ k: "Computer", v: shortHost(d.host) }] : []), { k: "Last check-in", v: beatTs ? ageText(ageS(beatTs)) : "never" }] },
    { key: "guard", state: guard.state, name: "Backup guard", line: guard.line, rows: [],
      text: [{ t: WATCHDOG_TEXT }, ...(guard.state === "asleep" ? [{ t: `It runs on the same Mac as ${NAME} and is not running either. The market is closed, so nothing trades now. Both must run before the next open.`, muted: true }] : [])] },
    { key: "deadman", state: dead.ok ? "ok" : "problem", name: "Last-resort stop", line: dead.line,
      text: [{ t: SAFETY_NET_TEXT }, ...(dead.problems.length ? [{ t: `Not ready: ${dead.problems.join("; ")}.` }] : [])],
      rows: [{ k: "Paper keys", v: dead.keys, tone: o.dm?.keys.verdict === "ok" ? "gain" : "loss" },
        { k: "Schedules", v: `${(o.dm?.jobs ?? h.deadman.jobs).filter((j) => j.active).length} of 2 active` },
        { k: "Last check", v: dead.last ? `${dateEt(dead.last.start)} ${clock(dead.last.start)} · ${dead.last.status}` : "not run yet" }] },
    { key: "account", state: account.state, word: account.word, ...(account.busy ? { busy: true } : {}), name: "Paper account", line: account.line, rows: [],
      text: [{ t: account.word ? blockDetail(engineBlock(d))! : account.state === "problem" ? `The paper account holds positions or orders ${NAME} didn't place. Buying stays off until it is clean.`
        : accountUnread(d, h.events) ? `${NAME} could not read the paper account, so it buys nothing until it can. It tries again every minute while it runs. Sales still go out.`
        : account.state === "ok" ? `The paper account holds only what ${NAME} placed.`
        : `${NAME} checks this at every check-in. The page cannot tell what the account holds right now.` }] },
    ...(stop ? [{ key: "stops" as const, state: stop.state, word: stop.word, name: "Stop orders", line: stop.line, ...(stop.sub ? { sub: stop.sub } : {}), rows: [],
      text: [{ t: holdingsLine(stops, NAME) }, ...(stops.byDesign.length ? [{ t: endLine(stops) }] : [])] }] : []),
    ...(feedView ? [{ key: "feed" as const, state: feedView.state, word: FEED_WORD[feedView.state], name: "Trade-halt list", line: feedView.line, rows: [], text: feedView.body.map((t) => ({ t })) }] : []),
    ...(recon ? [{ key: "books" as const, state: (recon.ok ? "ok" : !recon.close && (booksUnread(d) || oneStock(recon)) ? "unknown" : "problem") as CheckState, name: "Records and broker", line: reconLine(recon), rows: [], text: [] }] : []),
  ];
  // #1334 b: the live (not retired) multi-day rule's last decision and the next step (lib/nextaction.ts, the Home line)
  const rule = md?.rules.find((r) => !r.retired) ?? null;
  // R3-APP-2: what this run decided, never the engine's note of an evening that is no decision day (`last_decision`)
  const row = rule && obj(obj(md!.raw.rules)?.[rule.rule]), decided = date(obj(row?.standing)?.decided), last = decided ? `after the close of ${day(decided)}` : null;
  const next = run.kind === "paper" ? nextAction({ run, detail: engine?.detail, engine: { live: chip.live, asleep: chip.asleep, journal: chip.journal === true, lost: o.lost === true }, events: h.events, pending, holds: heldNames(stops) }) : null;
  const rhythm = rule ? rhythmOf(rule.rule, row) : null;
  // R4-APP-6: the engine reports the decisions of the run that goes on; of a run that is over it says nothing, so no row
  const decision = rule && ["scheduled", "running", "paused"].includes(run.status) ? {
    head: decisionHead(rhythm),
    line: next ?? (last ? `Last: ${last}` : "No decision of this run is known yet"),
    text: decisionText(rule.rule, rhythm),
    rows: [{ k: "Last decision", v: last ?? "none known of this run yet" }, ...(next ? [{ k: "Next", v: next.replace(/^Next: /, "") }] : [])] as Kv[],
  } : null;
  const recovered = h.events.filter((e) => e.type === "watchdog_recovered").map((e) => e.ts);
  const cleared = clearedFrom(h.events); // #483: a halt row stays on record after its halt was cleared
  return {
    engine, beatTs, md, checks, decision, recon, /** stocks with an order not read yet (lib/reconcile unreadText) */ unread: recon && !recon.close ? unreadIn(recon, h.events, run.id) : [], dead,
    shadow: shadowReviews(md, mine) as ShadowReview[], failing: shadowFailing(mine) as ShadowFailing[],
    pending: pending.length ? `Waiting for ${NAME}: ${pending.map((c) => commandText(c.kind)).join(", ")}` : null,
    halts: h.halts.slice(0, 12).map((x: Halt) => ({ x, at: `${dateEt(x.ts)} ${clock(x.ts)}`, why: x.reason ? engineWords(x.reason) : null,
      resolved: haltResolved(x, beatTs, recovered), cleared: clearedAt(x, cleared) })),
  };
}
export const NO_RECON = `${NAME} hasn't reported a check of its records against the broker yet. It checks again at its next start and shows any difference here.`;

/** The profile's tile under "Today": what of its safety nets is off. */
export const profileLine = (p: { kind: string; netsOff: string[]; filterOff: boolean }) =>
  (p.netsOff.length ? `${p.netsOff.length} safety net${p.netsOff.length === 1 ? "" : "s"} off` : p.filterOff ? "Market filter off" : p.kind === "custom" ? "No safety net is switched off" : "Its safety nets are on and locked");

/** #310: the shadow pre-open reviewer's words. */
export const NEWS = { tag: "watching only · no effect on trades", title: "News check (watching only)",
  text: "Before the open an AI reviewer reads each multi-day plan and says what it would allow, halve or veto. It only watches: the plan, the orders and the fills are the same with it on or off. Its record is kept to judge it later." } as const;
export const failingLine = (f: ShadowFailing) => `Failing: ${f.inARow !== null && f.inARow > 1 ? `${f.inARow} sessions in a row` : `since ${f.session ? day(f.session) : "its last run"}`}`;
export const failingText = (f: ShadowFailing) => `${ruleName(f.rule)}: ${shadowFailingText({ failures_in_a_row: f.inARow })}${f.session ? `, last on ${day(f.session)}` : ""}.${f.error ? ` Error: ${f.error}.` : ""} Nothing changes in the trades; it is worth a look at the AI key and budget.`;

const fin = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
/** S32/S36: today's LLM spend against the caps. `bar`: the share of the cap used (0-1). */
export function budgetView(b: LlmBudget, ss: { day_usd: number; day_cap: number; month_usd: number; month_cap: number; cards_today: number; lifetime_usd?: number | null; lifetime_cap?: number | null; over_reservation_calls?: number | null } | null | undefined) {
  const t = budgetText(b), [cls, label] = STATE_TAG[b.state] ?? STATE_TAG.ok;
  const purposes = Object.entries(b.by_purpose);
  // 0026/0027: one $150 cap on every AI dollar (the engine's calls and the stock summaries together), all time
  const life = fin(b.lifetime_usd) ?? fin(ss?.lifetime_usd), lifeCap = fin(b.caps.lifetime_hard) ?? fin(ss?.lifetime_cap) ?? 150;
  const summ = fin(b.lifetime_summaries_usd), over = fin(ss?.over_reservation_calls) ?? 0;
  const rows: (Kv & { bar?: number })[] = [
    { k: "Today", v: `${usd(b.day_usd)} / $${b.caps.daily_soft}`, bar: b.day_usd / b.caps.daily_soft },
    { k: "This month", v: `${usd(b.month_usd)} / $${b.caps.monthly_hard}`, bar: b.month_usd / b.caps.monthly_hard },
    { k: "Calls today", v: `${b.calls_today}${b.open_reserved_usd > 0 ? ` · ${usd(b.open_reserved_usd)} reserved` : ""}` },
    ...(purposes.length ? [{ k: "By purpose", v: purposes.map(([k, v]) => `${k} ${usd(v)}`).join(" · ") }] : []),
    ...(ss ? [{ k: "Stock summaries", v: `${usd(ss.day_usd)} / $${ss.day_cap.toFixed(2)} today · ${usd(ss.month_usd)} / $${ss.month_cap.toFixed(2)} this month · ${ss.cards_today} written today` }] : []),
    ...(life !== null ? [{ k: "All time", v: `${usd(life)} / $${lifeCap}${summ !== null && summ > 0 ? ` · ${usd(summ)} of it stock summaries` : ""}`, bar: life / lifeCap }] : []),
    ...(over > 0 ? [{ k: "Above reservation", v: `${over} summary call${over === 1 ? "" : "s"} cost more than ${over === 1 ? "it" : "they"} reserved`, tone: "warn" as const }] : []),
  ];
  return { label, cls, text: t.text, breach: t.tone === "breach", rows,
    foot: `Above $${b.caps.daily_soft} a day the rules decide alone; $${b.caps.monthly_alert} a month raises an alert; at $${b.caps.monthly_hard} no new entries${life !== null ? `; at $${lifeCap} in all, no AI call at all` : ""}. Each call reserves its worst case first, so the caps can't be overshot.` };
}

/** Which code the engine runs (heartbeat) and the strategy fingerprint it logged at its last start. */
export function versionView(h: Health) {
  const v = engineVersion(h), fp = v.start?.fingerprint;
  return { running: v.running, rules: fp?.rules ?? [],
    rows: [{ k: "Code version running now", v: v.running ?? "not reported", num: true },
      { k: "Last start", v: v.start ? `${dateEt(v.start.ts)} ${clock(v.start.ts)}${v.start.codeSha ? ` · code ${v.start.codeSha}` : ""}` : "not in the recent log", num: true },
      ...(fp && !fp.unknown && fp.all ? [{ k: "Strategy fingerprint", v: fp.all, num: true }] : []), ...(fp?.core ? [{ k: "Shared core", v: fp.core, num: true }] : [])] as Kv[],
    unknown: fp?.unknown ? "The engine couldn't compute its fingerprint at start, so no trade from this start counts toward a verdict." : null,
    mismatch: v.mismatch ? "The running code differs from the code at the last logged start; the start may be older than this log." : null,
    foot: "Evidence for a rule only counts while its part of the fingerprint (shared core plus the rule's own files) stays the same. Changing one rule doesn't restart another rule's count." };
}

/** One process of the engine's Mac, from its heartbeat. */
export function procView(h: { process: string; ts: string; detail?: Record<string, unknown> | null }, events?: Health["events"]) {
  const p = PROC[h.process] ?? { name: h.process, what: "", staleS: 120 };
  const age = ageS(h.ts), d = (h.detail ?? {}) as Record<string, unknown>;
  const ok = age <= p.staleS && d.state !== "stopped" && d.state !== "error";
  return { name: p.name, what: p.what, ok, stale: age > p.staleS, state: procState(d.state), code: typeof d.state === "string" ? d.state : null, age: ageText(age),
    detail: `${d.code_sha ? `code version ${d.code_sha} · ` : ""}${d.host ? `host ${String(d.host).slice(0, 12)} · ` : ""}${accountUnread(d, events) ? "account not read · " : d.account_clean === false ? "account NOT clean · " : ""}${d.halted ? "entries halted · " : ""}${typeof d.engine_heartbeat_age_s === "number" ? `sees engine ${Math.round(d.engine_heartbeat_age_s)} s` : ""}` };
}
