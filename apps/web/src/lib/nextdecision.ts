// The day of the next decision, for the header's strip and Safety's card. Apart from lib/nextaction.ts, which is in the
// first load: only pages loaded later say this.
import { ruleName } from "./explain";
import { date, dayText, etAt, etInstant, nextDecisionFill, obj, sessionsFrom, str, wd } from "./nextaction";
import { CLOSE_MIN, addDays, closeMin, hm, sendFromMin } from "./nyse";

/** The session after whose close the next decision is taken, from the orders that went out or are due. Null when the page
 *  cannot tell. */
function decisionSession(detail: unknown, now: number, states: readonly string[]): string | null {
  const md = obj(obj(detail)?.multi_day), today = etAt(now).day;
  if (!md || md.book === "ended") return null;
  const sessions = sessionsFrom(today, null, obj(detail)?.next_open);
  for (const [name, v] of Object.entries(obj(md.rules) ?? {})) {
    const r = obj(v), st = obj(r?.standing), fill = date(st?.fill_session), state = str(st?.state, 20);
    if (r?.retired === true || !fill || !state || !states.includes(state)) continue;
    const next = nextDecisionFill(name, fill, sessions), i = next ? sessions.indexOf(next) : -1;
    if (i >= 1) return sessions[i - 1];
  }
  return null;
}
/** W9-9 (audit 8): a weekday alone means this week's (Monday to Sunday, New York); another week's day has its date. */
const sameWeek = (d: string, today: string) => d < addDays(today, 7 - ((wd(today) + 6) % 7));
/** The day of the next decision ("today", "Tue", "Tue 29 Dec"), for the quiet status strip: the session before the next decision's
 *  orders. Null when a decision's orders are still to go out, or when the page cannot tell. */
export function nextDecision(detail: unknown, now = Date.now()): string | null {
  const d = decisionSession(detail, now, ["sent", "met"]), today = etAt(now).day;
  return d && (d === today ? "today" : sameWeek(d, today) ? dayText(d).split(" ")[0] : dayText(d));
}
/** The same day with the close it waits for, on the viewer's clock: "Today after 22:00", "Tue after 22:00"; a day of
 *  another week by its date. For Safety's status card. */
export function nextDecisionShort(detail: unknown, now = Date.now(), tz?: string): string | null {
  const d = decisionSession(detail, now, ["sent", "met", "due"]), today = etAt(now).day;
  if (!d) return null;
  if (!sameWeek(d, today)) return dayText(d);
  const at = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(etInstant(d, closeMin(d)));
  return `${d === today ? "Today" : dayText(d).split(" ")[0]} after ${at}`;
}

/** The weekly decision's sentence, with the order time of the next close: 12:50 ET on a day that closes at 13:00 (W9-8). */
export function decisionText(rule: string, now: number): string {
  const rhythm = rule === "trend_momentum" ? ", once a week" : rule === "mom_12_1_band" ? ", once a month" : "", { day: today, min } = etAt(now);
  const on = sessionsFrom(today).find((d) => d > today || min < closeMin(d))!, short = closeMin(on) < CLOSE_MIN;
  return `${ruleName(rule)} decides after a close${rhythm}, and its orders go out 10 minutes before the next close (${hm(sendFromMin(on))} ET${short ? `${on === today ? " today" : ` on ${dayText(on)}`}, a short day` : ""}).`;
}
