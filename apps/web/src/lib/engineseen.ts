// Two reads bring the engine's check-in: kb_overview (its own row) and kb_health (every process). When one of them fails
// the other still knows, so the header and Safety look at both and say the same.
type Beat = { process: string; ts: string };
type Health<B extends Beat> = { now: string; heartbeat: B[] };

/** `a`, with each process's row replaced by `b`'s where that is newer. The same list when nothing is. */
export function newestBeats<B extends Beat>(a: B[], b: B[] | undefined): B[] {
  const at = (x: Beat) => Date.parse(x.ts), newer = (Array.isArray(b) ? b : []).filter((x) => a.some((y) => y.process === x.process && at(x) > at(y)));
  return newer.length ? a.map((y) => newer.find((x) => x.process === y.process) ?? y) : a;
}
/** A health answer of the last 90 seconds found the engine's check-in older than that: then it is off, not unknown,
 *  whatever becomes of the other read. `now`: the server's clock. */
export function seenOff(h: Health<Beat> | undefined, now: number): boolean {
  const beat = h && Array.isArray(h.heartbeat) && h.heartbeat.find((x) => x.process === "engine"), read = h ? Date.parse(h.now) : NaN;
  return beat ? now - read <= 90_000 && read - Date.parse(beat.ts) > 90_000 : false;
}
