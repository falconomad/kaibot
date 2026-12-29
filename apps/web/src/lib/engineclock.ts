// The engine off outside market hours. It runs around the clock: the Mac's nightly shutdown was removed on 8 Dec 2026
// (docs/ops/incidents/2026-11-28-engine-silent.md, docs/ops/always_on.md). The time below is from that old schedule. It
// now only says from when an engine that is off counts as late before the open. An engine that is off outside market hours is a calm and neutral state, because nothing would trade; off during market hours (09:30-16:00
// ET on a trading day) it is the amber warning.
// Pure: unit-tested in nightfix.test.tsx.
import { NAME } from "../brand/brand";
import { clock } from "./fmt";
import type { Heartbeat } from "./api";
import { OPEN_MIN, closeMin, isTradingDay } from "./nyse";

/** By when it is expected before the open (Berlin time, weekdays). Not a schedule of the Mac. */
export const ENGINE_WAKE = { tz: "Europe/Berlin", h: 13, m: 45 } as const;

const parts = (d: Date, tz: string) => {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: tz, weekday: "short", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d).map((x) => [x.type, x.value]));
  return { wd: p.weekday as string, date: `${p.year}-${p.month}-${p.day}`, min: Number(p.hour) * 60 + Number(p.minute) };
};
const WEEKEND = ["Sat", "Sun"];

/** 09:30-16:00 ET on an NYSE trading day, 09:30-13:00 on an early close (lib/nyse.ts: holidays and early closes of
 *  2026-2027). Also closed when the engine's last heartbeat said the market was closed and its next open is still
 *  ahead (a closure the table does not know). An engine that died while trading said nothing of the sort, so a trading
 *  day's hours count as market hours. */
export function marketHours(now: Date, beat?: Pick<Heartbeat, "ts" | "detail"> | null): boolean {
  const et = parts(now, "America/New_York");
  if (WEEKEND.includes(et.wd) || !isTradingDay(et.date) || et.min < OPEN_MIN || et.min >= closeMin(et.date)) return false;
  const next = typeof beat?.detail?.next_open === "string" ? Date.parse(beat.detail.next_open) : NaN;
  if (beat?.detail?.state === "market_closed" && Number.isFinite(next) && next > now.getTime()) return false;
  return true;
}

export interface EngineClock { kind: "off" | "offline" | "late"; text: string; wake: string | null }

/** The state of an engine that is not live: offline during market hours (amber); late before the open when the Mac's
 *  wake time has passed without a heartbeat (amber, W-11); otherwise off, neutral. */
export function engineClock(now: Date, beat?: Pick<Heartbeat, "ts" | "detail"> | null, tz?: string): EngineClock {
  if (marketHours(now, beat)) return { kind: "offline", text: `${NAME} is not running · no new trades until it is back`, wake: null };
  // W-11 (#886): the Mac's wake time has passed on a trading day and the engine has not checked in: amber, not calm
  const late = lateSince(now, beat);
  if (late) {
    const at = clock(late, tz ?? Intl.DateTimeFormat().resolvedOptions().timeZone);
    return { kind: "late", text: `${NAME} expected since ${at}, not seen yet · check the Mac before the open`, wake: at };
  }
  // nothing here promises when it is back: no schedule stops or starts it, so something did (docs/ops/always_on.md)
  return { kind: "off", text: `${NAME} is not running · the market is closed · it must run before the next open`, wake: null };
}

/** Third audit, W-11 (#886): how long after the Mac's wake time an engine that has not checked in counts as late. */
export const LATE_AFTER_MIN = 10;

/** W-11: on a trading day, from the wake time plus LATE_AFTER_MIN until the open, an engine whose last heartbeat is from
 *  before today's wake time (or that never beat) is late: the Mac did not wake, or the engine did not start (the
 *  24-25 Nov sleep). Returns today's wake time, else null. The wake time is ENGINE_WAKE, a
 *  constant, not a report: the words say "expected", never "failed". */
export function lateSince(now: Date, beat?: Pick<Heartbeat, "ts"> | null): Date | null {
  const b = parts(now, ENGINE_WAKE.tz), et = parts(now, "America/New_York");
  if (WEEKEND.includes(b.wd) || WEEKEND.includes(et.wd) || !isTradingDay(et.date) || et.min >= OPEN_MIN) return null;
  // today's wake: 13:45 Berlin on Berlin's date, corrected for that day's offset
  const guess = new Date(Date.parse(`${b.date}T${String(ENGINE_WAKE.h).padStart(2, "0")}:${String(ENGINE_WAKE.m).padStart(2, "0")}:00Z`));
  const today = new Date(guess.getTime() - (parts(guess, ENGINE_WAKE.tz).min - (ENGINE_WAKE.h * 60 + ENGINE_WAKE.m)) * 60_000);
  if (now.getTime() < today.getTime() + LATE_AFTER_MIN * 60_000) return null;
  const seen = beat?.ts ? Date.parse(beat.ts) : NaN;
  return Number.isFinite(seen) && seen >= today.getTime() ? null : today;
}
