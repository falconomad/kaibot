// The day of the next decision, for the header's strip and Safety's card. Apart from lib/nextaction.ts, which is in the
// first load: only pages loaded later say this.
import { ruleName } from "./explain";
import { type Late, type NextInput, type Rhythm, dataLate, date, dayText, etAt, etInstant, decisionDay, firstFill, obj, saleAsked, sessionsFrom, str, wd } from "./nextaction";
import { NAME } from "../brand/brand";
import { CLOSE_MIN, SHORT_CLOSE_MIN, addDays, closeMin, hm } from "./nyse";

/** `day`: the next decision's day when none waits for these prices now (decisionAhead). */
export const lateText = (l: Late, day: string | null = null) => !l.held ? `The prices for ${dayText(l.session)} haven't arrived; ${NAME} is waiting`
  : `The prices for ${dayText(l.session)} are in${day ? ` and wait for your check; the next decision is ${day}` : `; ${NAME} decides once you have checked them`}`;
/** No decision comes any more, whatever the engine's report still names: the run is over, or its sale of everything is asked
 *  for and not carried out yet. The header and Safety, on the web and on the phones, all ask here (audit 8, W11-4 and W11-5). */
export const noDecision = (run: { status: string }, pending: NextInput["pending"]) => !["scheduled", "running", "paused"].includes(run.status) || !!saleAsked(pending);

/** The session after whose close the next decision is taken, from the orders that went out or are due; a past one was
 *  missed. Null when the page cannot tell. */
function decisionSession(detail: unknown, now: number, states: readonly string[], standard?: boolean): string | null {
  const md = obj(obj(detail)?.multi_day), et = etAt(now), today = et.day;
  if (!md || md.book === "ended") return null;
  const sessions = sessionsFrom(today, null, obj(detail)?.next_open);
  for (const [name, v] of Object.entries(obj(md.rules) ?? {})) {
    const told = obj(v), st = obj(told?.standing), state = str(st?.state, 20);
    const r = told && standard && !state && !date(told.next_fill) ? { ...told, next_fill: firstFill(name, et, sessions) } : told; // R3-APP-3
    if (!r || r.retired === true || (state ? !states.includes(state) || !date(st?.fill_session) : !!str(r.waiting) || !date(r.next_fill))) continue;
    const d = decisionDay(name, r, today, sessions);
    if (d) return d;
  }
  return null;
}
/** W9-9 (audit 8): a weekday alone means this week's (Monday to Sunday, New York); another week's day has its date. */
const sameWeek = (d: string, today: string) => d < addDays(today, 7 - ((wd(today) + 6) % 7));
/** The day of the next decision ("today", "Tue", "Tue 29 Dec"), for the quiet status strip: the session before the next decision's
 *  orders. Null when a decision's orders are still to go out, once today's close is past (only the prices are waited for
 *  then, and it is another day for a viewer in Europe), or when the page cannot tell. */
export function nextDecision(detail: unknown, now = Date.now(), /** Run.standard */ standard?: boolean): string | null {
  const d = decisionSession(detail, now, ["sent", "met"], standard), { day: today, min } = etAt(now);
  return d && (d > today || (d === today && min < closeMin(d))) ? (d === today ? "today" : sameWeek(d, today) ? dayText(d).split(" ")[0] : dayText(d)) : null;
}
/** The same day with the close it waits for, on the viewer's clock: "Today after 22:00", "Tue after 22:00"; a day of
 *  another week by its date; after that close, what it waits for; "Waiting" when it was to be taken already and they are late or held. For Safety's status card. */
export function nextDecisionShort(detail: unknown, now = Date.now(), tz?: string, /** Run.standard */ standard?: boolean): string | null {
  const d = decisionSession(detail, now, ["sent", "met", "due"], standard), { day: today, min } = etAt(now);
  if (d && (d < today || (d === today && min >= closeMin(d))) && dataLate(obj(detail)?.multi_day).length) return "Waiting";
  if (!d || d < today) return null;
  if (d === today && min >= closeMin(d)) return "Once prices are in"; // W11-6: never a time that is past
  if (!sameWeek(d, today)) return dayText(d);
  const t = etInstant(d, closeMin(d)), at = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(t);
  // R64-PHONE-1: the clock is the viewer's, so its day is too (in Asia the close is on the next morning)
  const on = (ms: number | Date) => new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(ms), own = on(t);
  return `${own === on(now) ? "Today" : dayText(own).split(" ")[0]} after ${at}`;
}

const OFTEN: Record<Rhythm, [string, string]> = { weekly: [", once a week", "Weekly decision"], two_weeks: [", once every two weeks", "Decision every two weeks"], monthly: [", once a month", "Monthly decision"], quarterly: [", once a quarter", "Quarterly decision"] };
/** Its name on Safety. */
export const decisionHead = (rhythm: Rhythm | null) => (rhythm ? OFTEN[rhythm][1] : "Decision");
/** The decision's sentence. It gives the order time of both kinds of day and names no day: which one the next orders
 *  go out on is the "Next" row's to say, under it in the same sheet (W9-8, W10-4). */
export function decisionText(rule: string, rhythm: Rhythm | null): string {
  return `${rule === "own_rule" ? "Your own rule" : ruleName(rule)} decides after a close${rhythm ? OFTEN[rhythm][0] : ""}, and its orders go out 10 minutes before the next close: ${hm(CLOSE_MIN - 10)} ET, or ${hm(SHORT_CLOSE_MIN - 10)} ET on a short day.`;
}
