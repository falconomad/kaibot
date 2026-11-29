// Third audit, W-12 (#886): the engine's heartbeat age is measured on the database's clock, not the viewer's. Pure
// apart from one module-level number: unit-tested in serverclock.test.ts.
//
// The heartbeat's `ts` is written by the engine and stored by the database. A device whose own clock is 5 minutes
// fast called a live engine "Not running"; one 5 minutes slow hid a dead engine for 5 minutes (and a heartbeat
// stamped ahead read as fresh). So every heartbeat age is taken against `serverNow()`: the device's clock corrected
// by the offset seen on the last answer that carried the server's time.
//
// Where the server's time comes from (no migration needed): kb_health's `now` (the database's now(), 0055 and
// before), polled every 60 s by the shell; and the Date header of /api/marks (same origin, already read for the
// prices' age, lib/marks.ts). The offset is the server's time less the middle of the request's round trip on the
// device; an answer whose round trip took longer than 10 s is not used. Until the first such answer (the first second
// or two after the page opens) the device's clock is used, as before.

const MAX_RTT_MS = 10_000;
let offset: number | null = null;

/** Record the server's time `server` (ISO or HTTP date) seen on an answer sent at `sent` and received at `received`
 *  (both on the device's clock, ms). A missing or unreadable time changes nothing. */
export function noteServerTime(server: string | null | undefined, sent: number, received: number): void {
  const t = typeof server === "string" ? Date.parse(server) : NaN;
  if (!Number.isFinite(t) || !Number.isFinite(sent) || !Number.isFinite(received) || received < sent || received - sent > MAX_RTT_MS) return;
  offset = t - (sent + received) / 2;
}

/** Now on the server's clock (ms): the device's clock until a server time has been seen. */
export const serverNow = (): number => Date.now() + (offset ?? 0);

/** The server's clock less the device's (ms); null until one has been seen. */
export const clockOffset = (): number | null => offset;

/** Tests: forget the offset. */
export const resetServerClock = (): void => { offset = null; };

/** A heartbeat stamped more than this far ahead of the server's clock: the engine's clock and the database's
 *  disagree, so its age says nothing about whether the engine is alive (W-12: "a negative age counted as fresh"). */
export const AHEAD_S = 30;
