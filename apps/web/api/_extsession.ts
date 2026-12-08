// #1070: the extended-hours windows of US stocks, in New York time. Shared by api/extended.ts (when it may ask Alpaca)
// and the page (lib/extended.ts: when it asks, and how a print is labelled). Not a Vercel function (leading "_").
// - Pre-market: 04:00-09:30 ET, Monday to Friday.
// - After hours: 16:00-20:00 ET, Monday to Friday.
// - Overnight: 20:00-04:00 ET, from Sunday evening to Friday morning (the 23/5 session, on the SIP since 6 Dec 2026;
//   it trades from 21:00, so 20:00-21:00 simply has no print yet).
// Anything else (09:30-16:00 on a weekday, Friday 20:00 to Sunday 20:00) is no extended window. NYSE holidays and early
// closes are not known here: the page also checks lib/nyse.ts (a holiday's daytime is no window, as a session's would
// be) and only shows prints after the booked close the pot is valued at. Pure: unit-tested in extended.test.ts.

export type ExtSession = "pre" | "after" | "overnight";

/** Display names, exactly as the page shows them. */
export const SESSION_LABEL: Readonly<Record<ExtSession, string>> = { pre: "Pre-market", after: "After hours", overnight: "Overnight" };

const PRE_FROM = 4 * 60, OPEN = 9 * 60 + 30, CLOSE = 16 * 60, AFTER_UNTIL = 20 * 60;
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];
const OVERNIGHT_EVENINGS = ["Sun", "Mon", "Tue", "Wed", "Thu"];

/** The weekday ("Mon"), ET date and minute of the day of `t` (ms) in New York. */
export function etParts(t: number): { wd: string; date: string; min: number } {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", year: "numeric",
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(t).map((x) => [x.type, x.value]));
  return { wd: p.weekday as string, date: `${p.year}-${p.month}-${p.day}`, min: Number(p.hour) * 60 + Number(p.minute) };
}

/** The extended window `t` falls in, or null (the regular session, the weekend). `close`: that day's regular close in
 *  minutes ET (16:00; 13:00 on an early close, which the page passes from lib/nyse.ts). */
export function extWindow(t: number, close = CLOSE): ExtSession | null {
  const { wd, min } = etParts(t);
  const weekday = WEEKDAYS.includes(wd);
  if (weekday && min >= PRE_FROM && min < OPEN) return "pre";
  if (weekday && min >= close && min < AFTER_UNTIL) return "after";
  if (min >= AFTER_UNTIL && OVERNIGHT_EVENINGS.includes(wd)) return "overnight";
  if (min < PRE_FROM && weekday) return "overnight";
  return null;
}

/** "03:12" in New York. */
export const etHm = (t: number) => {
  const { min } = etParts(t);
  return `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;
};
