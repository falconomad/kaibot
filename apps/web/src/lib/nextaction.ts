// "Next action" on Home (#604, ui_after_engine_v3 N5): one plain sentence that says what kaibo does next and when,
// and the late daily prices notice (#645: `multi_day_data_late`). Pure: unit-tested in nextaction.test.ts.
//
// Read only from what the page already has; every field is untrusted jsonb:
// - the engine heartbeat's `detail`: `state`, `next_open`, and `multi_day` {book, rules.<rule>: {retired, waiting,
//   note, last_decision, standing: {state, decided, fill_session, sent_on, late_of, short, replaced_by}}, data_late:
//   [{session, deadline, rules, why}]} (engine/live_daily.py `status`, engine/standing.py `summary`);
// - the engine's own `trading_state`, `entry_block` and `entry_block_why` (#446), read through lib/entryblock.ts: why
//   buys are blocked, in plain words. Third audit, W-3: the line printed the block's code ("buys on hold,
//   data_check"); no engine code or engine text is printed here any more. Absent: the line falls back to what the
//   other fields say;
// - kb_health's events when a page already fetched them: the latest `multi_day_carry` (risk_off: the market filter
//   holds the carried buys) and `multi_day_data_late` {session, strategy, deadline, why};
// - the market calendar: kb_market_notices' `sessions` (today when it trades, then the next ones; no early closes)
//   when cached, else the heartbeat's `next_open`, else NYSE days from lib/nyse.ts (weekdays without the holidays).
// Orders go out in the 15:50-15:57 ET window of their session (engine/live_daily.py SEND_FROM / SEND_UNTIL). On an
// early-close day (lib/nyse.ts EARLY_CLOSES) the window is the close minus 10 to minus 3 minutes: 12:50-12:57 ET.
import { refusedSales } from "./refusedsales";
import { needsStop } from "./exits";
import { blockWords, engineBlock } from "./entryblock";
import { MAYBE_PAUSED } from "./pausewords";
import { OPEN_MIN as OPEN, addDays, closeMin, hm, isTradingDay, sendFromMin, sendUntilMin } from "./nyse";
import { dateWord } from "./fmt";

type Ev = { type: string; ts: string; payload: Record<string, unknown> | null; run_id?: number | null };
export const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
export const str = (v: unknown, max = 120) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);
const DATE = /^\d{4}-\d{2}-\d{2}$/;
export const date = (v: unknown) => { const s = str(v, 10); return s && DATE.test(s) ? s : null; };

const ET = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
/** The New York date and minute of the day at `t`. */
export function etAt(t: number): { day: string; min: number } {
  const p = Object.fromEntries(ET.formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return { day: `${p.year}-${p.month}-${p.day}`, min: Number(p.hour) * 60 + Number(p.minute) };
}
const noon = (d: string) => new Date(`${d}T12:00:00Z`);
export const wd = (d: string) => noon(d).getUTCDay(); // 0 Sunday .. 6 Saturday
/** "Wed 25 Nov" */
export const dayText = (d: string) => dateWord(d); // #1328

/** The trading sessions from `today` on, as well as the page knows them: the calendar's list when it reaches past
 *  today, else NYSE days from the heartbeat's next open (a holiday it names is skipped), else NYSE days (lib/nyse.ts). */
export function sessionsFrom(today: string, calendar?: string[] | null, nextOpen?: unknown): string[] {
  const cal = (calendar ?? []).filter((d) => DATE.test(d) && d >= today).sort();
  const known = cal.some((d) => d > today);
  const t = typeof nextOpen === "string" ? Date.parse(nextOpen) : NaN;
  // past the calendar's last day (it lists six sessions) or without it: NYSE days
  const first = known ? addDays(cal.at(-1)!, 1) : Number.isFinite(t) && t > Date.parse(`${today}T00:00:00Z`) ? etAt(t).day : today;
  const out = known ? cal : [];
  for (let i = 0; out.length < 30 && i < 60; i++) {
    const d = addDays(first, i);
    if (isTradingDay(d)) out.push(d);
  }
  return out;
}

// ---------------------------------------------------------------- late daily prices (#645)

/** `held` (audit 8, D8-2): the prices are in, but the vendor changed many past values and a person must check them; `why`:
 *  the engine's own line. Another fetch changes nothing. */
export interface Late { session: string; rules: string[]; held?: true; why?: string }
const heldOf = (x: Record<string, unknown> | null | undefined) => (x?.held === true ? { held: true as const, ...(str(x.why, 200) ? { why: str(x.why, 200)! } : {}) } : {});

/** The daily prices that missed their deadline (03:30 ET the night after their session). The heartbeat's
 *  `multi_day.data_late` while the engine is live; otherwise (or as well) a `multi_day_data_late` event of a session
 *  that the rule has not decided on since (its `last_decision` is older). Newest session first, one per session. */
export function dataLate(md: unknown, events?: Ev[] | null): Late[] {
  const m = obj(md);
  const by = new Map<string, Late>();
  for (const x of Array.isArray(m?.data_late) ? (m!.data_late as unknown[]).slice(0, 10) : []) {
    const s = date(obj(x)?.session);
    if (!s) continue;
    const rules = Array.isArray(obj(x)?.rules) ? (obj(x)!.rules as unknown[]).flatMap((r) => (str(r, 80) ? [str(r, 80)!] : [])) : [];
    by.set(s, { session: s, rules, ...heldOf(obj(x)) });
  }
  const rules = obj(m?.rules) ?? {};
  for (const e of events ?? []) {
    if (e.type !== "multi_day_data_late") continue;
    const s = date(e.payload?.session), rule = str(e.payload?.strategy, 80);
    if (!s || by.has(s)) continue;
    const last = rule ? date(obj(rules[rule])?.last_decision) : null;
    if (last && last >= s) continue; // the rule decided on that session's prices after all
    by.set(s, { session: s, rules: rule ? [rule] : [], ...heldOf(e.payload) });
  }
  return [...by.values()].sort((a, b) => b.session.localeCompare(a.session));
}

/** "The prices for Tue 24 Nov haven't arrived; kaibo is waiting" */
/** What is wrong with them, apart from what waits for it. */
export const pricesWait = (l: Late) => `the prices for ${dayText(l.session)} ${l.held ? "wait for your check" : "haven't arrived"}`;
// ---------------------------------------------------------------- the next action

export interface NextInput {
  run: { id?: number; kind: string; status: string; unsure?: boolean; standard?: boolean };
  /** the engine heartbeat's `detail` */
  detail: unknown;
  /** the engine chip (Shell.engineChip) */
  engine: { live: boolean; asleep: boolean; journal?: boolean; /** this device's own connection is lost: nothing is known of the engine */ lost?: boolean };
  events?: Ev[] | null;
  /** the commands the engine has not carried out yet (kb_overview, kb_health `pending_commands`) */
  pending?: readonly { kind: string }[] | null;
  /** kb_market_notices' sessions, when cached */
  calendar?: string[] | null;
  /** how many stocks the book holds */
  held?: number;
  /** which, as held now; not given or null: not known (R50-PHONE-1: a refused sale that has gone through since is not tried again) */
  holds?: readonly string[] | null;
  now?: number;
  /** the viewer's time zone (default: this device's); a viewer outside New York also sees the time in theirs (#887) */
  tz?: string;
}

/** The instant of minute `min` of New York day `d` (ms). Exact for any minute after 05:00 ET (the send window). */
export function etInstant(d: string, min: number): number {
  const guess = Date.parse(`${d}T${hm(min)}:00Z`);
  const seen = etAt(guess);
  const diff = (seen.day < d ? -1440 : seen.day > d ? 1440 : 0) + seen.min - min;
  return guess - diff * 60_000;
}

/** Third audit, W-14 (#887): " (21:50 your time)" for a viewer outside New York; with the weekday when their day is
 *  another than New York's (" (Thu 05:50 your time)"). Empty in New York. */
export function localSuffix(d: string, min: number, tz?: string): string {
  const zone = tz ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (!zone || zone === "America/New_York") return "";
  const t = etInstant(d, min);
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "short", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  if (`${p.hour}:${p.minute}` === hm(min) && `${p.year}-${p.month}-${p.day}` === d) return "";
  return ` (${`${p.year}-${p.month}-${p.day}` === d ? "" : `${p.weekday} `}${p.hour}:${p.minute} your time)`;
}

/** How often a rule decides: what the engine reports (`rhythm`: a Custom run has its own), else what its name says
 *  (strategies/momentum.py is_weekly_decision; mom_12_1_band on a month's first session), else null. */
export type Rhythm = "weekly" | "two_weeks" | "monthly" | "quarterly";
const RHYTHM: Record<string, Rhythm> = { trend_momentum: "weekly", mom_12_1_band: "monthly", mom_12_1_band_nofilter: "monthly" };
/** The rhythm's orders, and those of the period that is on now. */
const ORDERS: Record<Rhythm, [string, string]> = { weekly: ["weekly orders", "this week's"], two_weeks: ["orders every two weeks,", "these two weeks'"], monthly: ["monthly orders", "this month's"], quarterly: ["quarterly orders", "this quarter's"] };
export function rhythmOf(rule: string, row?: Record<string, unknown> | null): Rhythm | null {
  const v = str(row?.rhythm);
  return v && Object.hasOwn(ORDERS, v) ? v as Rhythm : RHYTHM[rule.split("~", 1)[0].trim()] ?? null;
}

const OFF = "Next: nothing new until the engine runs again", HALTED = "Next: no order goes out while the engine is halted";

const FILTER = /market filter (is )?off/i;

/** "Sell everything" (also the one a new run begins with) that the engine has not carried out yet: no weekly orders and no
 *  decision come after it, so none is named. Never said as done: it is still to be carried out. */
export const saleAsked = (pending: NextInput["pending"]) => (Array.isArray(pending) ? pending as readonly { kind: string }[] : []).find((c) => c?.kind === "flatten_and_stop" || c?.kind === "new_run");

/** The sentence, or null when there is nothing to say (no multi-day book, a replay, an ended run, or a state a status
 *  row above already explains: a damaged journal, the book's end, every rule retired). */
export function nextAction(x: NextInput): string | null {
  const { run, detail, engine } = x;
  if (run.kind !== "paper" || !["scheduled", "running", "paused"].includes(run.status) || engine.journal) return null;
  if (engine.lost) return null; // W8-9 (audit 8): not known here is not "off"
  if (!engine.live && !engine.asleep) return OFF;
  const md = obj(obj(detail)?.multi_day);
  if (!md || md.book === "ended") return null;
  const rules = Object.entries(obj(md.rules) ?? {}).map(([name, v]) => [name, obj(v) ?? {}] as const).filter(([, r]) => r.retired !== true);
  if (!rules.length) return null;

  const now = x.now ?? Date.now(), et = etAt(now), today = et.day;
  const sessions = sessionsFrom(today, x.calendar, obj(detail)?.next_open);
  const isSession = (d: string) => sessions.includes(d);
  // the next session whose send window is still ahead: today's until 15:57 ET (12:57 on an early close), else the next one
  const open = (d: string) => d > today || (d === today && et.min < sendUntilMin(d));
  const sendDay = sessions.find(open) ?? null;
  const when = (d: string) => (d === today ? "today" : `on ${dayText(d)}`);
  const clockOf = (d: string, min: number) => `${hm(min)} ET${localSuffix(d, min, x.tz)}`;
  // W9-7 (audit 8): inside the window its start is past: "now", and until when
  const at = (d: string) => (d === today && et.min >= sendFromMin(d) ? `now, until ${clockOf(d, sendUntilMin(d))}` : `${when(d)} at ${clockOf(d, sendFromMin(d))}`);
  const marketOpen = isSession(today) && et.min >= OPEN && et.min < closeMin(today);
  const openDay = sessions.find((d) => d > today || (d === today && et.min < OPEN)) ?? null;
  // only a rule whose stocks rest a stop at the broker: the momentum rules sell by their list at a close and have none
  // by design (lib/exits.ts; the heartbeat's rules.<rule>.exit decides)
  const stops = rules.some(([name, r]) => needsStop(name, str(r.exit, 40)));
  const stopsLine = () => (x.held && openDay && stops ? `Next: stops checked at the open, ${dayText(openDay)} 09:30 ET` : null);

  // the engine's own report counts while it is live: a heartbeat from before its night says nothing about now
  const eb = engineBlock(engine.live ? detail : null);
  if (eb.state === "halted") return HALTED;
  const sale = saleAsked(x.pending);
  if (sale) return `Next: the sale of everything, ${sale.kind === "new_run" ? "for the new run" : "as you asked"}`;
  // W-2: nothing is said here about stop orders (whether a holding has one is the book's to say, lib/stopfacts.ts)
  if (run.status === "paused") return `Next: ${run.unsure ? MAYBE_PAUSED : "no new buys while the run is paused"}; sales still go out`;
  // W9-1 (audit 8): a hold stops new decisions only. What is decided goes out today, so it is said first, whatever waits.
  const late = dataLate(md, engine.live ? null : x.events)[0];
  const afterIt = (what: string) => (late ? `; ${what} waits for ${late.held ? "your check of " : ""}the prices for ${dayText(late.session)}` : "");
  const ahead = late ? decisionAhead(md, now, sessions) : null;
  const stateOf = (r: Record<string, unknown>) => str(obj(r.standing)?.state, 20);
  if (late) rules.sort(([, a], [, b]) => Number(stateOf(b) === "due") - Number(stateOf(a) === "due"));
  // the engine's block in plain words; the market filter is not a block of every buy (it holds the carried buys only)
  const filterOff = eb.code === "market_filter_off";
  // (an unknown block's words already start with "buys blocked": here the line has said "buys on hold")
  const block = filterOff ? null : eb.code === "unknown" ? "reason not known here" : blockWords(eb);
  // a block that is in force while the next orders are still days away: said as "now" (it may be over by then)
  const holdNow = block ? `; buys are on hold now, ${block}` : "";

  for (const [name, r] of rules) {
    const st = obj(r.standing);
    const state = str(st?.state, 20), fill = date(st?.fill_session), told = date(r.next_fill);
    if (!late && (str(r.waiting, 200) || state === "undecided")) return "Next: decision once the daily prices are in";
    // `told`: the engine's own word for the next orders' day; an older engine sends none, and the rule's name decides
    const nextFill = told ?? (fill ? nextDecisionFill(name, fill, sessions) : run.standard ? firstFill(name, et, sessions) : null), rhythm = rhythmOf(name, r);
    if (!state && !(nextFill && !late)) continue;
    if (state === "due" && fill) {
      const day = open(fill) ? fill : sendDay;
      if (!day) continue;
      // R6-APP-1: a decision is due, but which orders come of it is only known at the send: it can be none
      const head = `Next: any orders go out ${fill === day ? "" : "late, "}${at(day)}`;
      return `${head}${block ? `; buys on hold, ${block}` : ""}${afterIt("the decision after that")}`;
    }
    const again = refusedSales(x.events, run.id, x.holds, name); // R49-WEB-1: a refused sale goes out at the next session, whatever comes after it
    if (again && sendDay && sendDay > again.session && (!fill || again.session >= fill)) return `Next: the sale of ${again.names.join(", ")} is tried again ${at(sendDay)}`;
    const carries = (x.events ?? []).filter((e) => e.type === "multi_day_carry" && str(e.payload?.strategy, 80) === name
      && (!fill || (date(e.payload?.session) ?? "") > fill)).sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts)), carry = carries[0];
    // R52-WEB-1: what a price exit sold after the decision ("sold since the decision", engine/daily.py carry_targets) is not bought back before
    // the next one. R53-PHONE-1: a day on which more of it is sold leaves it out of the list, so an earlier day's word counts too
    const missing = (Array.isArray(st?.short) ? st.short : []).map((s) => String(Array.isArray(s) ? s[0] : s))
      .filter((s) => !carries.some((e) => !e.payload?.late_of && /^sold/.test(String(obj(e.payload?.skipped)?.[s]))));
    if (state === "sent" && missing.length) {
      const hold = block ?? (filterOff || carry?.payload?.risk_off === true || [r.note, r.waiting].some((s) => typeof s === "string" && FILTER.test(s))
        ? "the market was weak at the last check" : null); // R69-PHONE-1: the filter is read again only at the next send
      if (hold && late) continue; // nothing of this rule goes out: what waits is said below
      if (hold) return `Next: carried buys on hold, ${hold}`;
      // what the engine left out at today's send is not sent again today
      const skipped = sendDay === today && date(carry?.payload?.session) === today ? obj(carry?.payload?.skipped) ?? {} : {};
      const short = missing.filter((s) => !(s in skipped)).length;
      if (sendDay && short) return `Next: ${short} short buy${short === 1 ? "" : "s"} sent again ${at(sendDay)}${late && ahead ? `; ${pricesWait(late)}` : afterIt("the next decision")}`;
      if (!sendDay) continue; // all of them left out today: the orders after them come next
    }
    if (!late && (!state || ((state === "sent" || state === "met") && fill))) {
      if (!marketOpen) { const s = stopsLine(); if (s) return s; }
      // W-14 (#887): today's window is over and the standing decision is still last week's: never a time already past, nor
      // (an old report) a day already past
      // R64-WEB-1: the engine's record of that day's close says it had no decision to send: it makes that one up at the next session, unless that is
      // more than its five sessions away (DECISION_LOOKBACK). A day in the week of the orders already sent comes from a changed rule
      let back = sendDay ?? ""; for (let i = 0; i < 4 && back; i++) back = sessionBefore(back, sessions);
      const week = (d: string) => addDays(d, -((wd(d) + 6) % 7));
      if (nextFill && !open(nextFill) && !marketOpen && sendDay && nextFill >= back && (!fill || week(nextFill) > week(fill)) && (date(r.last_decision) ?? "") >= nextFill)
        return `Next: the decision missed for ${dayText(nextFill)} is made up once its prices are in; any orders go out late, ${at(sendDay)}`;
      if (nextFill && !open(nextFill))
        return `Next: ${nextFill === today ? `${rhythm ? ORDERS[rhythm][1] : "the"} orders were due today` : `orders were due on ${dayText(nextFill)}`} at ${hm(sendFromMin(nextFill))} ET; the engine has not reported them yet`;
      // W-14: one event, said with the rule's rhythm ("weekly orders"), not "next decision, orders" (two events merged)
      if (nextFill) return `Next: ${rhythm ? ORDERS[rhythm][0] : "the next decision's orders"} ${at(nextFill)}${holdNow}`;
    }
  }
  if (late && ahead) return `Next: decision ${ahead} after the close; ${pricesWait(late)}`;
  if (late) return `Next: decision once the prices for ${dayText(late.session)} ${late.held ? "are checked" : "arrive"}`;
  return (marketOpen ? null : stopsLine()) ?? (block ? `Next: no new buys for now, ${block}` : null);
}

/** The line for Home (owner, 23 Dec 2026: with nothing coming up the block is not shown, and it never takes two lines).
 *  A stopped or halted engine has nothing coming up; the header, the red bar and What to know say why. `short`: what fits
 *  one line of a phone, the time in the viewer's own zone when the sentence has it; screen readers hear the whole one. */
export function homeNext(x: NextInput): { text: string; short: string } | null {
  const text = nextAction(x);
  return !text || text === OFF || text === HALTED ? null : { text, short: shortNext(text) };
}
export function shortNext(text: string): string {
  const [head, hold] = text.split("; ");
  // W11-3: orders that go out while buys are blocked: the block stays, and what it needs of the one line comes from the words
  // around it (a late day's time)
  if (hold?.startsWith("buys on hold, ")) return `${words(head).replace("orders go out", "orders").replace(/ late, ([A-Z].*), \d\d:\d\d( ET)?$/, " late, $1")}; buys on hold`;
  return words(head);
}
function words(head: string): string {
  return head
    .replace(/\d\d:\d\d ET \((\d\d:\d\d) your time\)/, "$1").replace(/ \([A-Z][a-z]{2} \d\d:\d\d your time\)/, "")
    .replace(/ once the prices for .* are checked$/, " after your price check").replace(/ once the prices for .* arrive$/, " once prices arrive").replace("the daily prices", "prices")
    .replace("no new buys while the run is paused", "sales only, run paused").replace(/th[ei][^:]* orders were due today at .*/, "today's orders not reported yet")
    .replace(/orders were due on (.*) at .*/, "orders of $1 not reported yet").replace("every two weeks, ", "").replace(/the decision missed for .* is made up once.*/, "missed decision, made up late")
    .replace(/^(Next: no new buys for now), .*/, "$1").replace("the next decision's orders", "orders").replace("late, on", "late,").replace("sent again", "again").replace("the market was weak at the last check", "market was weak")
    .replace("checked at the open,", "checked").replace(" after the close", ", after close").replace(/ on (?=[A-Z][a-z]{2} \d)/, " ").replace(" at ", ", ");
}

/** The trading day before `d`: a day that the calendar covers counts only if it lists it, any other is an NYSE day. */
export function sessionBefore(d: string, sessions: string[]): string {
  do d = addDays(d, -1); while (!isTradingDay(d) || (d >= sessions[0] && d <= sessions.at(-1)! && !sessions.includes(d)));
  return d;
}
/** The session after whose close a rule takes its next decision, once the one that filled on `fill` is done. In the past:
 *  that decision was missed and still waits. Null when the page cannot tell. */
export function decisionDay(rule: string, row: Record<string, unknown>, today: string, sessions: string[]): string | null {
  const told = date(row.next_fill), fill = date(obj(row.standing)?.fill_session);
  if (told) return sessionBefore(told, sessions);
  if (!fill) return null;
  const all: string[] = [];
  for (let d = fill < addDays(today, -60) ? addDays(today, -60) : fill; d <= today; d = addDays(d, 1)) if (isTradingDay(d) && !sessions.includes(d)) all.push(d);
  all.push(...sessions);
  const next = nextDecisionFill(rule, fill, all), i = next ? all.indexOf(next) : -1;
  return i > 0 ? all[i - 1] : null;
}
/** An open hold is reported also when no decision waits for it (engine `_late_now`). Then this is the day of the next
 *  decision, "today" or "on Tue 29 Dec"; null when one waits now, or when the page cannot tell. */
export function decisionAhead(multiDay: unknown, now: number, sessions?: string[]): string | null {
  const { day: today, min } = etAt(now), days: string[] = [];
  for (const [name, v] of Object.entries(obj(obj(multiDay)?.rules) ?? {})) {
    const r = obj(v);
    if (!r || r.retired === true) continue;
    const d = !str(r.waiting) && str(obj(r.standing)?.state) !== "undecided" ? decisionDay(name, r, today, sessions ?? sessionsFrom(today)) : null;
    if (!d || d < today || (d === today && min >= closeMin(d))) return null;
    days.push(d);
  }
  const first = days.sort()[0];
  return !first ? null : first === today ? "today" : `on ${dayText(first)}`;
}

/** R3-APP-3: the first orders of a run on the standard rule that has decided nothing yet (the engine names no day then), as the
 *  Rule page has them (lib/rule.ts nextWeekly). */
export function firstFill(rule: string, { day, min }: { day: string; min: number }, sessions: string[]): string | null {
  const d = rule === "trend_momentum" ? nextDecisionFill(rule, addDays(day, -7), sessions) : null, was = d && wd(sessionBefore(d, sessions));
  // this week's day is past: its window today is over, or an earlier session of the week was the one
  return d && was && ((d === day && min >= sendUntilMin(d)) || (was >= 3 && was < wd(d))) ? nextDecisionFill(rule, d, sessions) : d;
}
/** The fill session of a rule's next decision after the one that filled on `fill`: trend_momentum decides weekly and
 *  fills on the first session of a week on Wednesday or later (strategies/momentum.py is_weekly_decision);
 *  mom_12_1_band on the first session of a month. Null for another rule, or past the sessions the page knows. */
export function nextDecisionFill(rule: string, fill: string, sessions: string[]): string | null {
  const base = rule.split("~", 1)[0];
  if (base === "trend_momentum") {
    const nextMonday = addDays(fill, ((8 - wd(fill)) % 7) || 7);
    return sessions.find((d) => d >= nextMonday && wd(d) >= 3) ?? null;
  }
  if (base === "mom_12_1_band") return sessions.find((d) => d.slice(0, 7) > fill.slice(0, 7)) ?? null;
  return null;
}
